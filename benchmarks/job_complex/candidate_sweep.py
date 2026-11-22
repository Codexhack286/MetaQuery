"""Bounded JOB-Complex native-versus-candidate diagnostic."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import psycopg

from adaptivedb.candidate_search.models import HintSet
from adaptivedb.validator.shadow_executor import ShadowExecutor
from benchmarks.job_complex.native_pilot import load_queries, result_hash

CANDIDATES = {
    "hash-only": HintSet(
        enable_hashjoin=True,
        enable_mergejoin=False,
        enable_nestloop=False,
    ),
    "merge-only": HintSet(
        enable_hashjoin=False,
        enable_mergejoin=True,
        enable_nestloop=False,
    ),
    "nested-only": HintSet(
        enable_hashjoin=False,
        enable_mergejoin=False,
        enable_nestloop=True,
    ),
    "index-only": HintSet(
        enable_seqscan=False,
        enable_indexscan=True,
        enable_bitmapscan=False,
    ),
    "seq-only": HintSet(
        enable_seqscan=True,
        enable_indexscan=False,
        enable_bitmapscan=False,
    ),
    "workmem-256mb": HintSet(work_mem_kb=256 * 1024),
    "low-random-page-cost": HintSet(random_page_cost=1.1),
}


def execute_trial(
    connection: psycopg.Connection,
    query: str,
    hint_set: HintSet,
    timeout_ms: int,
) -> dict:
    started = time.perf_counter()
    try:
        with connection.transaction():
            connection.execute("SET TRANSACTION READ ONLY")
            connection.execute(
                f"SET LOCAL statement_timeout = '{timeout_ms}ms'"
            )
            for command in hint_set.to_local_set_commands():
                connection.execute(command)
            rows = connection.execute(query).fetchall()
            elapsed = (time.perf_counter() - started) * 1000
        return {
            "status": "ok",
            "latency_ms": elapsed,
            "rows": len(rows),
            "result_hash": result_hash(rows),
        }
    except psycopg.errors.QueryCanceled:
        return {
            "status": "statement_timeout",
            "latency_ms": None,
            "rows": None,
            "result_hash": None,
        }
    except psycopg.Error as exc:
        return {
            "status": type(exc).__name__,
            "latency_ms": None,
            "rows": None,
            "result_hash": None,
        }


def explain_plan(
    connection: psycopg.Connection,
    query: str,
    hint_set: HintSet,
) -> dict:
    with connection.transaction():
        connection.execute("SET TRANSACTION READ ONLY")
        for command in hint_set.to_local_set_commands():
            connection.execute(command)
        plan = connection.execute(
            f"EXPLAIN (FORMAT JSON) {query}"
        ).fetchone()[0][0]["Plan"]
    return {
        "plan_hash": ShadowExecutor._compute_plan_hash(plan),
        "estimated_cost": plan.get("Total Cost"),
    }


def run_sweep(
    primary_dsn: str,
    shadow_dsn: str,
    sql_file: Path,
    output: Path,
    query_numbers: list[int],
    repetitions: int = 3,
) -> dict:
    if output.exists():
        raise FileExistsError("preserve existing JOB-Complex candidate output")
    queries = load_queries(sql_file)
    records = []

    with psycopg.connect(primary_dsn, autocommit=False) as primary:
        with psycopg.connect(shadow_dsn, autocommit=False) as shadow:
            for number in query_numbers:
                if number not in range(1, 31):
                    raise ValueError("JOB-Complex query number must be 1-30")
                query = queries[number - 1]
                native_trials = [
                    execute_trial(primary, query, HintSet(), 30_000)
                    for _ in range(repetitions)
                ]
                native_ok = [
                    trial for trial in native_trials
                    if trial["status"] == "ok"
                ]
                native_reference = (
                    (native_ok[0]["rows"], native_ok[0]["result_hash"])
                    if native_ok else None
                )
                arms = []

                for name, hint_set in CANDIDATES.items():
                    plan = explain_plan(shadow, query, hint_set)
                    candidate_trials = [
                        execute_trial(shadow, query, hint_set, 30_000)
                        for _ in range(repetitions)
                    ]
                    candidate_ok = [
                        trial for trial in candidate_trials
                        if trial["status"] == "ok"
                    ]
                    latencies = [
                        trial["latency_ms"] for trial in candidate_ok
                        if trial["latency_ms"] is not None
                    ]
                    correct = bool(candidate_ok) and all(
                        (trial["rows"], trial["result_hash"]) == native_reference
                        for trial in candidate_ok
                    )
                    arm = {
                        "candidate": name,
                        "plan_hash": plan["plan_hash"],
                        "estimated_cost": plan["estimated_cost"],
                        "trials": candidate_trials,
                        "median_latency_ms": (
                            sorted(latencies)[len(latencies) // 2]
                            if latencies else None
                        ),
                        "correct": correct,
                    }
                    if native_reference and arm["median_latency_ms"] is not None:
                        native_latencies = [
                            trial["latency_ms"] for trial in native_trials
                            if trial["status"] == "ok"
                        ]
                        if native_latencies:
                            native_median = sorted(native_latencies)[
                                len(native_latencies) // 2
                            ]
                            arm["paired_saving_ms"] = (
                                native_median - arm["median_latency_ms"]
                            )
                    arms.append(arm)

                records.append(
                    {
                        "query_id": f"job_complex_{number:02d}",
                        "native_trials": native_trials,
                        "native_reference": native_reference,
                        "arms": arms,
                    }
                )
                output.parent.mkdir(parents=True, exist_ok=True)
                partial_report = {
                    "kind": "job_complex_bounded_candidate_sweep",
                    "source_revision":
                        "3c02814a0374072825caba67c8cd909c80c4a5e4",
                    "repetitions": repetitions,
                    "records": records,
                    "status": "incomplete",
                    "limitations": [
                        "Candidate-only diagnostic",
                        "No held-out policy promotion",
                        "Candidate order fixed by declared arm dictionary",
                        "Correctness requires native rows/result hash",
                    ],
                }
                output.write_text(
                    json.dumps(partial_report, indent=2) + "\n",
                    encoding="utf-8",
                )
                print(
                    f"job_complex_{number:02d}: "
                    f"{len(arms)} arms evaluated",
                    flush=True,
                )

    report = {
        "kind": "job_complex_bounded_candidate_sweep",
        "source_revision": "3c02814a0374072825caba67c8cd909c80c4a5e4",
        "repetitions": repetitions,
        "records": records,
        "status": "complete",
        "limitations": [
            "Candidate-only diagnostic",
            "No held-out policy promotion",
            "Candidate order fixed by declared arm dictionary",
            "Correctness requires native rows/result hash",
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--primary-dsn",
        default="postgresql://adaptivedb:adaptivedb_secret@localhost:5432/"
        "metaquery_job_primary_v1",
    )
    parser.add_argument(
        "--shadow-dsn",
        default="postgresql://adaptivedb:adaptivedb_secret@localhost:5433/"
        "metaquery_job_shadow_v1",
    )
    parser.add_argument(
        "--sql",
        type=Path,
        default=Path("data/job-complex-source/JOB-Complex.sql"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "experiments/results/job-complex/candidate-sweep-2026-11-22-r1.json"
        ),
    )
    parser.add_argument("--queries", nargs="+", type=int, default=[5, 12, 11, 23, 24, 15, 22, 18, 30])
    args = parser.parse_args()
    report = run_sweep(
        args.primary_dsn,
        args.shadow_dsn,
        args.sql,
        args.output,
        args.queries,
    )
    print(json.dumps({"queries": len(report["records"]), "arms": len(CANDIDATES)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
