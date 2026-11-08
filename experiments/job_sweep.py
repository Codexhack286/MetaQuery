"""Run a small, reproducible Join Order Benchmark (JOB) plan sweep.

The IMDB/JOB schema and data are external benchmark assets. This runner assumes
they have already been loaded into the shadow database and never modifies the
schema. It interleaves native and hint arms, verifies result hashes, and keeps
raw per-trial evidence for later analysis.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
from pathlib import Path
from statistics import median
from typing import Any

import psycopg

from adaptivedb.candidate_search.models import HintSet

JOB_ARMS: dict[str, HintSet] = {
    "native": HintSet(),
    "nested-loop": HintSet(enable_hashjoin=False, enable_mergejoin=False, enable_nestloop=True),
    "hash-join": HintSet(enable_hashjoin=True, enable_mergejoin=False, enable_nestloop=False),
    "merge-join": HintSet(enable_hashjoin=False, enable_mergejoin=True, enable_nestloop=False),
    "index-only": HintSet(enable_seqscan=False, enable_indexscan=True, enable_bitmapscan=False),
    "low-random-page-cost": HintSet(random_page_cost=1.1),
}


def _result_hash(rows: list[tuple[Any, ...]]) -> str:
    payload = json.dumps(rows, default=str, separators=(",", ":"), sort_keys=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def _execute_trial(connection: psycopg.Connection, query: str, hints: HintSet) -> dict[str, Any]:
    started = time.perf_counter()
    with connection.transaction():
        for command in hints.to_local_set_commands():
            connection.execute(command)
        plan = connection.execute(
            f"EXPLAIN (FORMAT JSON) {query}"
        ).fetchone()[0][0]
        rows = connection.execute(query).fetchall()
    elapsed_ms = (time.perf_counter() - started) * 1000
    return {
        "latency_ms": elapsed_ms,
        "rows": len(rows),
        "result_hash": _result_hash(rows),
        "plan_hash": hashlib.sha256(
            json.dumps(plan, sort_keys=True, default=str).encode()
        ).hexdigest(),
    }


def run_job_sweep(
    dsn: str,
    query_file: Path,
    output_file: Path,
    trials: int = 5,
    seed: int = 42,
) -> None:
    if trials < 1:
        raise ValueError("trials must be at least 1")
    queries = json.loads(query_file.read_text(encoding="utf-8"))
    rng = random.Random(seed)
    results: list[dict[str, Any]] = []

    with psycopg.connect(dsn, autocommit=False) as connection:
        for entry in queries:
            query_id = entry["id"]
            query = entry["sql"]
            order = [
                arm
                for _ in range(trials)
                for arm in JOB_ARMS
            ]
            rng.shuffle(order)
            trials_by_arm: dict[str, list[dict[str, Any]]] = {
                arm: [] for arm in JOB_ARMS
            }
            for arm in order:
                try:
                    trials_by_arm[arm].append(
                        _execute_trial(connection, query, JOB_ARMS[arm])
                    )
                except psycopg.errors.UndefinedTable as exc:
                    raise RuntimeError(
                        "JOB tables are missing. Load the official IMDB/JOB data "
                        "before running this sweep."
                    ) from exc

            native = trials_by_arm["native"]
            native_hash = native[0]["result_hash"]
            native_rows = native[0]["rows"]
            native_median = median(item["latency_ms"] for item in native)
            arms = []
            for arm, measurements in trials_by_arm.items():
                med = median(item["latency_ms"] for item in measurements)
                arms.append(
                    {
                        "arm": arm,
                        "trials": measurements,
                        "median_latency_ms": med,
                        "median_delta_ms": native_median - med,
                        "correct": all(
                            item["rows"] == native_rows
                            and item["result_hash"] == native_hash
                            for item in measurements
                        ),
                        "plan_hashes": sorted({item["plan_hash"] for item in measurements}),
                        "plan_diverges": any(
                            item["plan_hash"] != native[0]["plan_hash"]
                            for item in measurements
                        ),
                    }
                )
            results.append({"query_id": query_id, "arms": arms, "seed": seed})

    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps(results, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", default="postgresql://adaptivedb:adaptivedb_secret@localhost:5433/adaptivedb_shadow")
    parser.add_argument("--queries", type=Path, default=Path("benchmarks/job/queries/sample.json"))
    parser.add_argument("--output", type=Path, default=Path("experiments/results/job-sweep/results.json"))
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    run_job_sweep(args.dsn, args.queries, args.output, args.trials, args.seed)


if __name__ == "__main__":
    main()
