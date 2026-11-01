"""Evaluate the opportunity gate on a mixed scan workload."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import psycopg

from experiments.baselines.heuristic_adaptive import gate_for_validation

QUERIES = {
    "scan_rare": "SELECT count(*), sum(amount) FROM scan_orders WHERE status = 'RARE';",
    "scan_medium": "SELECT count(*), sum(amount) FROM scan_orders WHERE status = 'MEDIUM';",
    "scan_common": "SELECT count(*), sum(amount) FROM scan_orders WHERE status = 'COMMON';",
}


def _measure(conn, sql: str) -> tuple[float, int, str]:
    import hashlib

    started = time.perf_counter()
    rows = conn.execute(sql).fetchall()
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    result_hash = hashlib.sha256(
        json.dumps(rows, default=str, separators=(",", ":")).encode()
    ).hexdigest()
    return elapsed_ms, len(rows), result_hash


def run_gate_benchmark(
    dsn: str,
    output: Path,
    repetitions: int = 20,
    latency_threshold_ms: float = 1.0,
    frequency_threshold: float = 5.0,
    min_net_benefit_ratio: float = 0.05,
    min_expected_savings_ms: float = 50.0,
) -> None:
    results = []
    with psycopg.connect(dsn, autocommit=True) as connection:
        for query_id, sql in QUERIES.items():
            samples = [_measure(connection, sql) for _ in range(repetitions)]
            latencies = [sample[0] for sample in samples]
            native_ms = sorted(latencies)[len(latencies) // 2]
            gated, reason = gate_for_validation(
                native_ms,
                repetitions,
                latency_threshold_ms,
                frequency_threshold,
                min_net_benefit_ratio,
                min_expected_savings_ms,
            )
            results.append(
                {
                    "query_id": query_id,
                    "repetitions": repetitions,
                    "median_native_ms": native_ms,
                    "p95_native_ms": sorted(latencies)[int(len(latencies) * 0.95) - 1],
                    "rows_consistent": len({sample[1] for sample in samples}) == 1,
                    "hash_consistent": len({sample[2] for sample in samples}) == 1,
                    "gate_search": gated,
                    "gate_skip_reason": reason,
                }
            )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2))
    for result in results:
        print(
            f"{result['query_id']}: median={result['median_native_ms']:.3f}ms "
            f"p95={result['p95_native_ms']:.3f}ms "
            f"search={result['gate_search']} reason={result['gate_skip_reason']}"
        )
    print(f"Saved mixed-workload gate results to {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dsn",
        default=os.getenv("SHADOW_POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5433/adaptivedb_shadow"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("experiments/results/mixed-workload-gate/results.json"),
    )
    parser.add_argument("--repetitions", type=int, default=20)
    args = parser.parse_args()
    run_gate_benchmark(args.dsn, args.output, repetitions=args.repetitions)


if __name__ == "__main__":
    main()
