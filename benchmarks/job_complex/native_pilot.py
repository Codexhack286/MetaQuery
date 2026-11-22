"""Native-only diagnostic for the public JOB-Complex 30-query workload."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import psycopg


def load_queries(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    queries = [item.strip().rstrip(";") for item in text.split(";") if item.strip()]
    if len(queries) != 30:
        raise ValueError(f"JOB-Complex requires 30 queries, found {len(queries)}")
    return queries


def result_hash(rows: list[tuple]) -> str:
    payload = json.dumps(rows, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def run_native_pilot(
    dsn: str,
    sql_file: Path,
    output: Path,
    repetitions: int = 3,
    timeout_ms: int = 30_000,
) -> dict:
    if output.exists():
        raise FileExistsError("preserve existing JOB-Complex pilot output")
    queries = load_queries(sql_file)
    records = []
    started = time.perf_counter()

    with psycopg.connect(dsn, autocommit=False, connect_timeout=10) as connection:
        for index, query in enumerate(queries, 1):
            latencies = []
            reference = None
            status = "ok"
            try:
                for _ in range(repetitions):
                    with connection.transaction():
                        connection.execute("SET TRANSACTION READ ONLY")
                        connection.execute(
                            f"SET LOCAL statement_timeout = '{timeout_ms}ms'"
                        )
                        query_started = time.perf_counter()
                        rows = connection.execute(query).fetchall()
                        elapsed = (time.perf_counter() - query_started) * 1000
                        latencies.append(elapsed)
                    digest = result_hash(rows)
                    if reference is None:
                        reference = (len(rows), digest)
                    elif reference != (len(rows), digest):
                        raise RuntimeError(
                            f"JOB-Complex q{index} result changed across repetitions"
                        )
            except psycopg.errors.QueryCanceled:
                status = "statement_timeout"
            except psycopg.Error as exc:
                status = type(exc).__name__

            records.append(
                {
                    "query_id": f"job_complex_{index:02d}",
                    "status": status,
                    "latencies_ms": latencies,
                    "median_latency_ms": (
                        sorted(latencies)[len(latencies) // 2] if latencies else None
                    ),
                    "rows": reference[0] if reference else None,
                    "result_hash": reference[1] if reference else None,
                }
            )
            print(
                f"job_complex_{index:02d}: {status}",
                flush=True,
            )

    elapsed = time.perf_counter() - started
    report = {
        "kind": "job_complex_native_pilot",
        "status": "complete",
        "source_revision": "3c02814a0374072825caba67c8cd909c80c4a5e4",
        "queries": 30,
        "repetitions": repetitions,
        "elapsed_seconds": elapsed,
        "records": records,
        "limitations": [
            "Native PostgreSQL diagnostic only",
            "No candidate plans or promotions",
            "Cache state uncontrolled",
            "One million-scale dataset",
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError("preserve existing JOB-Complex pilot output")
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dsn",
        default="postgresql://adaptivedb:adaptivedb_secret@localhost:5432/"
        "metaquery_job_primary_v1",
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
            "experiments/results/job-complex/native-pilot-2026-11-22-r1.json"
        ),
    )
    parser.add_argument("--repetitions", type=int, default=3)
    args = parser.parse_args()
    report = run_native_pilot(
        args.dsn,
        args.sql,
        args.output,
        repetitions=args.repetitions,
    )
    print(
        json.dumps(
            {
                "ok": sum(record["status"] == "ok" for record in report["records"]),
                "timeouts": sum(
                    record["status"] == "statement_timeout"
                    for record in report["records"]
                ),
                "elapsed_seconds": report["elapsed_seconds"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
