"""Held-out confirmation for the strongest TPC-DS candidate pilot arm."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import duckdb
import psycopg

from adaptivedb.candidate_search.models import HintSet
from adaptivedb.validator.shadow_executor import ShadowExecutor


def get_query(query_id: int, duckdb_path: Path) -> str:
    with duckdb.connect(str(duckdb_path), read_only=True) as connection:
        row = connection.execute(
            "SELECT query FROM tpcds_queries() WHERE query_nr = ?",
            (query_id,),
        ).fetchone()
    if row is None:
        raise ValueError(f"TPC-DS query {query_id} not found")
    return row[0]


def result_hash(rows: list[tuple]) -> str:
    payload = json.dumps(rows, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def run_arm(
    connection: psycopg.Connection,
    query: str,
    hint_set: HintSet,
) -> dict:
    started = time.perf_counter()
    with connection.transaction():
        connection.execute("SET TRANSACTION READ ONLY")
        connection.execute("SET LOCAL statement_timeout = '30000ms'")
        for command in hint_set.to_local_set_commands():
            connection.execute(command)
        plan = connection.execute(
            f"EXPLAIN (FORMAT JSON) {query}"
        ).fetchone()[0][0]["Plan"]
        rows = connection.execute(query).fetchall()
    elapsed = (time.perf_counter() - started) * 1000
    return {
        "latency_ms": elapsed,
        "rows": len(rows),
        "result_hash": result_hash(rows),
        "plan_hash": ShadowExecutor._compute_plan_hash(plan),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--duckdb",
        type=Path,
        default=Path("data/tpcds-scale1.duckdb"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "experiments/results/tpcds/heldout-q95-hash-2026-11-22-r1.json"
        ),
    )
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError("preserve existing held-out confirmation output")

    query = get_query(95, args.duckdb)
    hints = HintSet(
        enable_hashjoin=True,
        enable_mergejoin=False,
        enable_nestloop=False,
    )
    pairs = []
    with psycopg.connect(
        "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/"
        "metaquery_tpcds_primary_v1",
        autocommit=False,
    ) as primary:
        with psycopg.connect(
            "postgresql://adaptivedb:adaptivedb_secret@localhost:5433/"
            "metaquery_tpcds_shadow_v1",
            autocommit=False,
        ) as shadow:
            for index in range(5):
                candidate_first = index % 2 == 1
                order = (
                    ("candidate", "native")
                    if candidate_first
                    else ("native", "candidate")
                )
                samples = {}
                for arm in order:
                    if arm == "native":
                        samples[arm] = run_arm(primary, query, HintSet())
                    else:
                        samples[arm] = run_arm(shadow, query, hints)
                pairs.append(
                    {
                        "index": index,
                        "candidate_first": candidate_first,
                        "native": samples["native"],
                        "candidate": samples["candidate"],
                        "saving_ms": (
                            samples["native"]["latency_ms"]
                            - samples["candidate"]["latency_ms"]
                        ),
                        "correct": (
                            samples["native"]["rows"]
                            == samples["candidate"]["rows"]
                            and samples["native"]["result_hash"]
                            == samples["candidate"]["result_hash"]
                        ),
                        "plan_divergent": (
                            samples["native"]["plan_hash"]
                            != samples["candidate"]["plan_hash"]
                        ),
                    }
                )
                print(f"pair {index + 1}: saving={pairs[-1]['saving_ms']:.1f} ms", flush=True)

    savings = [pair["saving_ms"] for pair in pairs]
    report = {
        "kind": "tpcds_heldout_confirmation",
        "query_id": "tpcds_95",
        "candidate": "hash-only",
        "pairs": pairs,
        "median_saving_ms": sorted(savings)[len(savings) // 2],
        "all_correct": all(pair["correct"] for pair in pairs),
        "all_plan_divergent": all(pair["plan_divergent"] for pair in pairs),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "median_saving_ms": report["median_saving_ms"],
        "all_correct": report["all_correct"],
        "all_plan_divergent": report["all_plan_divergent"],
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
