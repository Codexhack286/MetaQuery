# Static threshold gate baseline.
# Optimizes queries above a fixed frequency+latency threshold using a fixed hint set.
# Represents the "simple heuristic" baseline from PRD §4.2.
from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path

import psycopg

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

_DEFAULT_HINT = "SET enable_hashjoin = on; SET enable_nestloop = off;"
_LATENCY_THRESHOLD_MS = 500.0
_FREQUENCY_THRESHOLD = 5.0


def run_static_threshold(
    dsn: str,
    query_file: Path,
    output_file: Path,
    runs: int = 3,
    warmup_runs: int = 0,
) -> None:
    """
    Run queries with a static threshold policy:
      - If avg latency > threshold → apply default hint set
      - Otherwise → run natively
    """
    queries = json.loads(query_file.read_text())
    results = []

    with psycopg.connect(dsn, autocommit=True) as conn:
        for entry in queries:
            for _ in range(warmup_runs):
                conn.execute(
                    f"EXPLAIN (ANALYZE, FORMAT JSON) {entry['sql']}"
                ).fetchone()

        # First pass: measure native latency to decide threshold
        decision_started = time.perf_counter()
        native_latencies: dict[str, float] = {}
        for entry in queries:
            cur = conn.execute(f"EXPLAIN (ANALYZE, FORMAT JSON) {entry['sql']}")
            plan = cur.fetchone()[0]
            native_latencies[entry["id"]] = plan[0].get("Execution Time", 0.0)
        decision_overhead_ms = (time.perf_counter() - decision_started) * 1000.0

        # Second pass: apply hints if above threshold
        for entry in queries:
            qid = entry["id"]
            sql = entry["sql"]
            native_avg = native_latencies.get(qid, 0.0)

            use_hint = native_avg >= _LATENCY_THRESHOLD_MS
            hint_cmds = _DEFAULT_HINT.split(";") if use_hint else []

            latencies = []
            for _ in range(runs):
                with conn.transaction():
                    for cmd in hint_cmds:
                        if cmd.strip():
                            conn.execute(cmd.strip())
                    cur = conn.execute(f"EXPLAIN (ANALYZE, FORMAT JSON) {sql}")
                    plan = cur.fetchone()[0]
                    latencies.append(plan[0].get("Execution Time", 0.0))

            avg = sum(latencies) / len(latencies)
            results.append({
                "query_id": qid,
                "method": "static_threshold",
                "hint_applied": use_hint,
                "native_avg_ms": native_avg,
                "decision_overhead_ms": decision_overhead_ms / max(len(queries), 1),
                "latencies_ms": latencies,
                "avg_ms": avg,
            })
            logger.info("Query %s: avg=%.1fms (hint=%s)", qid, avg, use_hint)

    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps(results, indent=2))
    logger.info("Static threshold results written to %s", output_file)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsn", default="postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb")
    parser.add_argument("--queries", type=Path, default=Path("benchmarks/job/queries/sample.json"))
    parser.add_argument("--output", type=Path, default=Path("experiments/results/static_threshold.json"))
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    run_static_threshold(args.dsn, args.queries, args.output, args.runs)
