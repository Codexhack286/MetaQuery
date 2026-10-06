"""Sweep AdaptiveShop analytics queries over hint candidates (new trace family).

Output envelope mirrors experiments/join_sweep.py so experiments/trace_builder.py
ingests it unchanged (query_id carried in selectivity_percent).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import psycopg

from adaptivedb.candidate_search.models import HintSet
from experiments.baselines.heuristic_adaptive import _estimate_plan_full, _run_query
from experiments.plan_capture import compact_plan_features
from experiments.proof_harness import summarize_trials

_CANDIDATES = {
    "default": HintSet(),
    "hash_only": HintSet(enable_hashjoin=True, enable_nestloop=False, enable_mergejoin=False),
    "merge_only": HintSet(enable_hashjoin=False, enable_nestloop=False, enable_mergejoin=True),
    "nested_only": HintSet(enable_hashjoin=False, enable_nestloop=True, enable_mergejoin=False),
    "index_only": HintSet(enable_seqscan=False, enable_indexscan=True),
    "bitmap_only": HintSet(enable_seqscan=False, enable_indexscan=False, enable_bitmapscan=True),
    "seq_only": HintSet(enable_seqscan=True, enable_indexscan=False, enable_bitmapscan=False),
}


def run_shop_sweep(dsn: str, query_file: Path, output_file: Path, trials: int = 3) -> None:
    queries = json.loads(query_file.read_text())
    results = []
    with psycopg.connect(dsn, autocommit=False) as connection:
        for q in queries:
            query, qid = q["sql"], q["query_id"]
            baseline_cost, baseline_hash, baseline_root = _estimate_plan_full(connection, query)
            baseline_plan = compact_plan_features(f"shop:{qid}", baseline_root)
            base_trials = [_run_query(connection, query)[0] for _ in range(max(1, trials))]
            base_stats = summarize_trials(base_trials)
            _, baseline_rows, baseline_result_hash = _run_query(connection, query)
            candidates = []
            for name, hint_set in _CANDIDATES.items():
                cost, plan_hash, root = _estimate_plan_full(connection, query, hint_set)
                trial_ms, rows, result_hash = [], baseline_rows, baseline_result_hash
                for _ in range(max(1, trials)):
                    m_ms, rows, result_hash = _run_query(connection, query, hint_set)
                    trial_ms.append(m_ms)
                stats = summarize_trials(trial_ms)
                plan = compact_plan_features(f"shop:{qid}", root)
                candidates.append({
                    "candidate": name,
                    "plan_hash": plan_hash,
                    "plan_divergence": plan_hash != baseline_hash,
                    "estimated_cost": cost,
                    "estimated_improvement": cost < baseline_cost,
                    "est_cost_ratio": cost / max(baseline_cost, 1e-9),
                    "est_rows_ratio": plan["plan_est_rows"] / max(baseline_plan["plan_est_rows"], 1e-9),
                    "plan": plan,
                    "measured_ms": stats["mean"],
                    "measured_ms_trials": trial_ms,
                    "measured_std": stats["std"],
                    "measured_improvement": stats["mean"] < base_stats["mean"],
                    "correct": rows == baseline_rows and result_hash == baseline_result_hash,
                })
            results.append({
                "selectivity_percent": qid,
                "baseline_plan_hash": baseline_hash,
                "baseline_cost": baseline_cost,
                "baseline_ms": base_stats["mean"],
                "baseline_plan": baseline_plan,
                "candidates": candidates,
            })
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps(results, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dsn",
        default="postgresql://adaptivedb:adaptivedb_secret@localhost:5433/adaptivedb_shadow",
    )
    parser.add_argument(
        "--queries",
        type=Path,
        default=Path("benchmarks/adaptiveshop/queries/analytics.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("experiments/results/shop-sweep/results.json"),
    )
    parser.add_argument("--trials", type=int, default=3)
    args = parser.parse_args()
    run_shop_sweep(args.dsn, args.queries, args.output, trials=args.trials)


if __name__ == "__main__":
    main()
