# Baseline experiment: native PostgreSQL only (no AdaptiveDB)
# Collects per-query latencies against the primary DB for comparison.
from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path

import psycopg

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def run_native_baseline(
    dsn: str,
    query_file: Path,
    output_file: Path,
    runs: int = 3,
    warmup_runs: int = 0,
) -> None:
    """Run each query in query_file against native PostgreSQL and record latencies."""
    queries = json.loads(query_file.read_text())
    results = []

    with psycopg.connect(dsn, autocommit=True) as conn:
        for entry in queries:
            qid = entry["id"]
            sql = entry["sql"]
            for _ in range(warmup_runs):
                conn.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}").fetchone()
            latencies = []
            for _ in range(runs):
                t0 = time.perf_counter()
                cur = conn.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}")
                plan = cur.fetchone()[0]
                elapsed_ms = (time.perf_counter() - t0) * 1000
                # Use execution time from EXPLAIN ANALYZE
                exec_time = plan[0].get("Execution Time", elapsed_ms)
                latencies.append(exec_time)

            avg = sum(latencies) / len(latencies)
            results.append({"query_id": qid, "method": "native", "latencies_ms": latencies, "avg_ms": avg})
            logger.info("Query %s: avg=%.1fms", qid, avg)

    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps(results, indent=2))
    logger.info("Native baseline results written to %s", output_file)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Native PostgreSQL baseline")
    parser.add_argument("--dsn", default="postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb")
    parser.add_argument("--queries", type=Path, default=Path("benchmarks/job/queries/sample.json"))
    parser.add_argument("--output", type=Path, default=Path("experiments/results/native_baseline.json"))
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    run_native_baseline(args.dsn, args.queries, args.output, args.runs)
