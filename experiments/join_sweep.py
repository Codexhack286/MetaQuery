"""Sweep join selectivity and report native/candidate planner outcomes."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import psycopg

from adaptivedb.candidate_search.models import HintSet
from experiments.baselines.heuristic_adaptive import _estimate_plan_full, _run_query
from experiments.plan_capture import compact_plan_features

_CANDIDATES = {
    "default": HintSet(),
    "hash_only": HintSet(enable_hashjoin=True, enable_nestloop=False, enable_mergejoin=False),
    "merge_only": HintSet(enable_hashjoin=False, enable_nestloop=False, enable_mergejoin=True),
    "nested_only": HintSet(enable_hashjoin=False, enable_nestloop=True, enable_mergejoin=False),
}


def run_sweep(dsn: str, output_file: Path, selectivities: list[int], trials: int = 1) -> None:
    from experiments.proof_harness import summarize_trials
    query_template = (
        "SELECT count(*), sum(o.amount) FROM crossover_customers c "
        "JOIN crossover_orders o ON o.customer_id = c.customer_id "
        "WHERE c.customer_id % 100 < {percent};"
    )
    results = []
    with psycopg.connect(dsn, autocommit=False) as connection:
        for percent in selectivities:
            query = query_template.format(percent=percent)
            pattern = f"join_crossover:{percent}"
            baseline_cost, baseline_hash, baseline_root = _estimate_plan_full(connection, query)
            baseline_plan = compact_plan_features(pattern, baseline_root)
            baseline_ms, baseline_rows, baseline_result_hash = _run_query(connection, query)
            candidates = []
            for name, hint_set in _CANDIDATES.items():
                cost, plan_hash, root = _estimate_plan_full(connection, query, hint_set)
                trial_ms: list[float] = []
                rows, result_hash = baseline_rows, baseline_result_hash
                for _ in range(max(1, trials)):
                    m_ms, rows, result_hash = _run_query(connection, query, hint_set)
                    trial_ms.append(m_ms)
                stats = summarize_trials(trial_ms)
                plan = compact_plan_features(pattern, root)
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
                    "measured_improvement": stats["mean"] < baseline_ms,
                    "correct": rows == baseline_rows and result_hash == baseline_result_hash,
                })
            results.append({
                "selectivity_percent": percent,
                "baseline_plan_hash": baseline_hash,
                "baseline_cost": baseline_cost,
                "baseline_ms": baseline_ms,
                "baseline_plan": baseline_plan,
                "candidates": candidates,
            })
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps(results, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", default="postgresql://adaptivedb:adaptivedb_secret@localhost:5433/adaptivedb_shadow")
    parser.add_argument("--output", type=Path, default=Path("experiments/results/join-sweep/results.json"))
    parser.add_argument("--selectivities", type=int, nargs="+", default=[1, 5, 10, 25, 50, 75, 100])
    parser.add_argument("--trials", type=int, default=1)
    args = parser.parse_args()
    run_sweep(args.dsn, args.output, args.selectivities, trials=args.trials)


if __name__ == "__main__":
    main()