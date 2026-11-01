"""Measure separated parallel-worker and setup-cost arms on the scan fixture."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import time
from pathlib import Path
from statistics import median

import psycopg

from adaptivedb.candidate_search.models import HintSet
from adaptivedb.config import get_settings
from adaptivedb.validator.shadow_executor import ShadowExecutor

TRIALS = 10
PROCESS_RUNS = 5
EXPECTED_REPETITIONS = 20
QUERIES = {
    "scan_rare": "SELECT count(*), sum(amount) FROM scan_orders WHERE status = 'RARE';",
    "scan_medium": "SELECT count(*), sum(amount) FROM scan_orders WHERE status = 'MEDIUM';",
    "scan_common": "SELECT count(*), sum(amount) FROM scan_orders WHERE status = 'COMMON';",
}

FACTORIAL_ARMS = {
    "native": HintSet(),
    "workers-2": HintSet(max_parallel_workers_per_gather=2),
    "workers-4": HintSet(max_parallel_workers_per_gather=4),
    "workers-8": HintSet(max_parallel_workers_per_gather=8),
    "setup-100:native": HintSet(parallel_setup_cost=100.0),
    "setup-100:workers-2": HintSet(
        max_parallel_workers_per_gather=2, parallel_setup_cost=100.0
    ),
    "setup-100:workers-4": HintSet(
        max_parallel_workers_per_gather=4, parallel_setup_cost=100.0
    ),
    "setup-100:workers-8": HintSet(
        max_parallel_workers_per_gather=8, parallel_setup_cost=100.0
    ),
}
LEGACY_ARMS = {
    "old:baseline": HintSet(),
    "old:hash-only": HintSet(
        enable_hashjoin=True,
        enable_nestloop=False,
        enable_mergejoin=False,
    ),
    "old:merge-only": HintSet(
        enable_hashjoin=False,
        enable_nestloop=False,
        enable_mergejoin=True,
    ),
    "old:nested-only": HintSet(
        enable_hashjoin=False,
        enable_nestloop=True,
        enable_mergejoin=False,
    ),
    "old:index-only": HintSet(enable_seqscan=False, enable_indexscan=True),
    "old:bitmap-only": HintSet(enable_seqscan=False, enable_bitmapscan=True),
    "old:seq-only": HintSet(enable_seqscan=True, enable_indexscan=False),
}
ARMS = {**FACTORIAL_ARMS, **LEGACY_ARMS}


def _result_hash(rows) -> str:
    return hashlib.sha256(
        json.dumps(rows, default=str, separators=(",", ":")).encode()
    ).hexdigest()


def _worker_evidence(node: dict) -> tuple[int, int, bool]:
    planned = int(node.get("Workers Planned", 0))
    launched = int(node.get("Workers Launched", 0))
    parallel = bool(node.get("Parallel Aware", False))
    for child in node.get("Plans", []):
        child_planned, child_launched, child_parallel = _worker_evidence(child)
        planned = max(planned, child_planned)
        launched = max(launched, child_launched)
        parallel = parallel or child_parallel
    return planned, launched, parallel


def _run_query_trial(conn, sql: str, hint_set: HintSet) -> dict:
    commands = hint_set.to_local_set_commands()
    with conn.transaction():
        for command in commands:
            conn.execute(command)
        explain_started = time.perf_counter()
        plan = conn.execute(f"EXPLAIN (FORMAT JSON) {sql}").fetchone()[0][0]
        explain_ms = (time.perf_counter() - explain_started) * 1000.0
        root = plan["Plan"]
        analyzed_started = time.perf_counter()
        analyzed = conn.execute(
            f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}"
        ).fetchone()[0][0]
        analyze_call_ms = (time.perf_counter() - analyzed_started) * 1000.0
        analyzed_root = analyzed["Plan"]
        execution_ms = float(analyzed.get("Execution Time", analyze_call_ms))
        fetch_started = time.perf_counter()
        rows_data = conn.execute(sql).fetchall()
        fetch_ms = (time.perf_counter() - fetch_started) * 1000.0
    rows = len(rows_data)
    result_hash = _result_hash(rows_data)
    workers_planned, workers_launched, parallel_aware = _worker_evidence(analyzed_root)
    return {
        "latency_ms": execution_ms,
        "rows": rows,
        "result_hash": result_hash,
        "plan_hash": ShadowExecutor._compute_plan_hash(analyzed_root),
        "estimated_cost": float(root.get("Total Cost", 0.0)),
        "explain_ms": explain_ms,
        "analyze_call_ms": analyze_call_ms,
        "fetch_ms": fetch_ms,
        "validation_overhead_ms": explain_ms + analyze_call_ms + fetch_ms,
        "workers_planned": workers_planned,
        "workers_launched": workers_launched,
        "parallel_aware": parallel_aware,
    }


def run_sweep(
    dsn: str,
    output_file: Path,
    trials: int = TRIALS,
    process_runs: int = 3,
    seed: int = 42,
) -> None:
    if trials < 1:
        raise ValueError("trials must be positive")
    results = []
    for process_run in range(process_runs):
        rng = random.Random(seed + process_run)
        with psycopg.connect(dsn, autocommit=False) as connection:
            for query_id, sql in QUERIES.items():
                arm_trials = {name: [] for name in ARMS}
                order = list(ARMS)
                for trial in range(trials):
                    rng.shuffle(order)
                    for arm_name in order:
                        measurement = _run_query_trial(connection, sql, ARMS[arm_name])
                        measurement["trial"] = trial + 1
                        arm_trials[arm_name].append(measurement)

                baseline_trials = arm_trials["native"]
                baseline_rows = baseline_trials[0]["rows"]
                baseline_hash = baseline_trials[0]["result_hash"]
                native_latency = median(item["latency_ms"] for item in baseline_trials)
                query_result = {
                    "query_id": query_id,
                    "process_run": process_run + 1,
                    "trials": trials,
                    "seed": seed + process_run,
                    "seed_affects_fixture": False,
                    "baseline_plan_hash": baseline_trials[0]["plan_hash"],
                    "baseline_rows": baseline_rows,
                    "baseline_result_hash": baseline_hash,
                    "native_median_latency_ms": native_latency,
                    "native_latencies_ms": [item["latency_ms"] for item in baseline_trials],
                    "arms": [],
                }
                for arm_name, measurements in arm_trials.items():
                    latencies = [item["latency_ms"] for item in measurements]
                    median_latency = median(latencies)
                    overhead = median(item["validation_overhead_ms"] for item in measurements)
                    saving_per_rep = native_latency - median_latency
                    net_benefit = saving_per_rep * EXPECTED_REPETITIONS - overhead
                    query_result["arms"].append(
                        {
                            "arm": arm_name,
                            "plan_hash": measurements[0]["plan_hash"],
                            "plan_hashes": sorted({item["plan_hash"] for item in measurements}),
                            "estimated_cost": median(
                                item["estimated_cost"] for item in measurements
                            ),
                            "median_latency_ms": median_latency,
                            "latencies_ms": latencies,
                            "validation_overhead_ms": overhead,
                            "explain_ms": median(item["explain_ms"] for item in measurements),
                            "analyze_call_ms": median(
                                item["analyze_call_ms"] for item in measurements
                            ),
                            "fetch_ms": median(item["fetch_ms"] for item in measurements),
                            "workers_planned": max(
                                item["workers_planned"] for item in measurements
                            ),
                            "workers_launched": max(
                                item["workers_launched"] for item in measurements
                            ),
                            "parallel_aware": any(
                                item["parallel_aware"] for item in measurements
                            ),
                            "plan_divergent": measurements[0]["plan_hash"]
                            != baseline_trials[0]["plan_hash"],
                            "net_benefit_ms": net_benefit,
                            "break_even_repetitions": (
                                int(overhead / saving_per_rep) + 1 if saving_per_rep > 0 else None
                            ),
                            "rows_verified": all(
                                item["rows"] == baseline_rows for item in measurements
                            ),
                            "result_hash_verified": all(
                                item["result_hash"] == baseline_hash for item in measurements
                            ),
                        }
                    )
                results.append(query_result)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps(results, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dsn",
        default=os.getenv(
            "SHADOW_POSTGRES_DSN",
            get_settings().shadow_postgres.dsn,
        ),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("experiments/results/scan-parallel/results.json"),
    )
    parser.add_argument("--trials", type=int, default=TRIALS)
    parser.add_argument("--process-runs", type=int, default=PROCESS_RUNS)
    args = parser.parse_args()
    run_sweep(
        args.dsn,
        args.output,
        trials=args.trials,
        process_runs=args.process_runs,
    )
    print(f"Saved scan parallel sweep to {args.output}")


if __name__ == "__main__":
    main()
