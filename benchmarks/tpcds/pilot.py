"""Native and bounded candidate pilot for ten TPC-DS scale-1 queries."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import psycopg

from adaptivedb.candidate_search.models import HintSet
from adaptivedb.validator.shadow_executor import ShadowExecutor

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
    "seq-only": HintSet(
        enable_seqscan=True,
        enable_indexscan=False,
        enable_bitmapscan=False,
    ),
    "index-only": HintSet(
        enable_seqscan=False,
        enable_indexscan=True,
        enable_bitmapscan=False,
    ),
    "workmem-256mb": HintSet(work_mem_kb=262_144),
    "low-random-page-cost": HintSet(random_page_cost=1.1),
}


def result_hash(rows: list[tuple]) -> str:
    payload = json.dumps(rows, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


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
            connection.execute(f"SET LOCAL statement_timeout = '{timeout_ms}ms'")
            for command in hint_set.to_local_set_commands():
                connection.execute(command)
            rows = connection.execute(query).fetchall()
        return {
            "status": "ok",
            "latency_ms": (time.perf_counter() - started) * 1000,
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


def run_pilot(
    primary_dsn: str,
    shadow_dsn: str,
    query_file: Path,
    output: Path,
    repetitions: int = 3,
    timeout_ms: int = 30_000,
) -> dict:
    if output.exists():
        raise FileExistsError("preserve existing TPC-DS pilot output")
    queries = json.loads(query_file.read_text(encoding="utf-8"))
    records = []

    with psycopg.connect(primary_dsn, autocommit=False) as primary:
        with psycopg.connect(shadow_dsn, autocommit=False) as shadow:
            for query_entry in queries:
                query_id = query_entry["query_id"]
                query = query_entry["sql"]
                native_trials = [
                    execute_trial(primary, query, HintSet(), timeout_ms)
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
                        execute_trial(shadow, query, hint_set, timeout_ms)
                        for _ in range(repetitions)
                    ]
                    candidate_ok = [
                        trial for trial in candidate_trials
                        if trial["status"] == "ok"
                    ]
                    latencies = [
                        trial["latency_ms"] for trial in candidate_ok
                    ]
                    candidate_median = (
                        sorted(latencies)[len(latencies) // 2]
                        if latencies else None
                    )
                    correct = bool(candidate_ok) and all(
                        (trial["rows"], trial["result_hash"]) == native_reference
                        for trial in candidate_ok
                    )
                    arm = {
                        "candidate": name,
                        "plan_hash": plan["plan_hash"],
                        "estimated_cost": plan["estimated_cost"],
                        "trials": candidate_trials,
                        "median_latency_ms": candidate_median,
                        "correct": correct,
                    }
                    if native_reference and candidate_median is not None:
                        native_latencies = [
                            trial["latency_ms"] for trial in native_ok
                        ]
                        native_median = sorted(native_latencies)[
                            len(native_latencies) // 2
                        ]
                        arm["paired_saving_ms"] = (
                            native_median - candidate_median
                        )
                    arms.append(arm)

                records.append(
                    {
                        "query_id": query_id,
                        "native_trials": native_trials,
                        "native_reference": native_reference,
                        "arms": arms,
                    }
                )
                print(f"{query_id}: 7 arms evaluated", flush=True)
                output.parent.mkdir(parents=True, exist_ok=True)
                partial = {
                    "kind": "tpcds_bounded_candidate_pilot",
                    "scale": 1,
                    "repetitions": repetitions,
                    "status": "incomplete",
                    "records": records,
                }
                output.write_text(
                    json.dumps(partial, indent=2) + "\n",
                    encoding="utf-8",
                )

    report = {
        "kind": "tpcds_bounded_candidate_pilot",
        "scale": 1,
        "repetitions": repetitions,
        "status": "complete",
        "records": records,
    }
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--primary-dsn",
        default="postgresql://adaptivedb:adaptivedb_secret@localhost:5432/"
        "metaquery_tpcds_primary_v1",
    )
    parser.add_argument(
        "--shadow-dsn",
        default="postgresql://adaptivedb:adaptivedb_secret@localhost:5433/"
        "metaquery_tpcds_shadow_v1",
    )
    parser.add_argument(
        "--queries",
        type=Path,
        default=Path("benchmarks/tpcds/queries/candidate_sweep.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "experiments/results/tpcds/candidate-pilot-2026-11-22-r1.json"
        ),
    )
    args = parser.parse_args()
    report = run_pilot(
        args.primary_dsn,
        args.shadow_dsn,
        args.queries,
        args.output,
    )
    print(json.dumps({"queries": len(report["records"]), "arms": 7}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
