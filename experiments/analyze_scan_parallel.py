"""Analyze replicated scan-parallel sweep results with paired deltas."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from statistics import median

BOOTSTRAP_SAMPLES = 10_000


def _percentile(samples: list[float], probability: float) -> float:
    ordered = sorted(samples)
    index = min(int(probability * len(ordered)), len(ordered) - 1)
    return ordered[index]


def _bootstrap_ci(samples: list[float], seed: int) -> tuple[float, float]:
    if not samples:
        raise ValueError("samples must be non-empty")
    rng = random.Random(seed)
    estimates = [
        median(rng.choices(samples, k=len(samples)))
        for _ in range(BOOTSTRAP_SAMPLES)
    ]
    return _percentile(estimates, 0.025), _percentile(estimates, 0.975)


def analyze(data: list[dict], seed: int = 42) -> list[dict]:
    summaries = []
    for query_id in sorted({item["query_id"] for item in data}):
        query_runs = [item for item in data if item["query_id"] == query_id]
        arms = sorted({arm["arm"] for item in query_runs for arm in item["arms"]})
        for arm_name in arms:
            if arm_name == "native":
                continue
            paired_deltas: list[float] = []
            arm_records = []
            for run in query_runs:
                arm = next(row for row in run["arms"] if row["arm"] == arm_name)
                arm_records.append(arm)
                paired_deltas.extend(
                    candidate - baseline
                    for candidate, baseline in zip(
                        arm["latencies_ms"], run["native_latencies_ms"], strict=True
                    )
                )
            improvements = [-delta for delta in paired_deltas]
            ci_low, ci_high = _bootstrap_ci(improvements, seed + len(summaries))
            median_improvement = median(improvements)
            positive_net = sum(
                record["net_benefit_ms"] > 0 for record in arm_records
            )
            correctness = all(
                record["rows_verified"] and record["result_hash_verified"]
                for record in arm_records
            )
            divergent = all(record["plan_divergent"] for record in arm_records)
            robust = (
                correctness
                and divergent
                and median_improvement > 0
                and ci_low > 0
                and positive_net == len(arm_records)
            )
            summaries.append(
                {
                    "query_id": query_id,
                    "arm": arm_name,
                    "process_runs": len(arm_records),
                    "trial_count": len(paired_deltas),
                    "median_improvement_ms": median_improvement,
                    "median_improvement_pct": (
                        median_improvement
                        / median(
                            baseline
                            for run in query_runs
                            for baseline in run["native_latencies_ms"]
                        )
                        * 100.0
                    ),
                    "bootstrap_ci95_ms": [ci_low, ci_high],
                    "positive_net_benefit_runs": positive_net,
                    "correctness_verified": correctness,
                    "plan_divergent_every_run": divergent,
                    "robust_winner": robust,
                }
            )
    return summaries


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("experiments/results/scan-parallel/results.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("experiments/results/scan-parallel/analysis.json"),
    )
    args = parser.parse_args()
    summaries = analyze(json.loads(args.input.read_text()))
    args.output.write_text(json.dumps(summaries, indent=2))
    for summary in summaries:
        print(
            f"{summary['query_id']} {summary['arm']}: "
            f"median improvement={summary['median_improvement_ms']:.3f}ms "
            f"CI95=[{summary['bootstrap_ci95_ms'][0]:.3f}, "
            f"{summary['bootstrap_ci95_ms'][1]:.3f}] "
            f"net-positive={summary['positive_net_benefit_runs']}/"
            f"{summary['process_runs']} robust={summary['robust_winner']}"
        )
    print(f"Saved analysis to {args.output}")


if __name__ == "__main__":
    main()
