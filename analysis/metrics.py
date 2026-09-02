"""
AdaptiveDB Metrics — compute research-grade evaluation metrics.

Implements the primary metrics from PRD §7.4:
  - End-to-end workload runtime
  - Net speedup (after optimization overhead)
  - Optimization overhead
  - P95/P99 latency
  - Resource consumption
  - Optimization hit rate
  - Regret
  - Adaptation time
  - Regression severity
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence


@dataclass
class WorkloadMetrics:
    """Aggregated metrics for a completed experiment run."""
    # Latency
    mean_latency_ms: float = 0.0
    median_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0
    p99_latency_ms: float = 0.0
    geometric_mean_latency_ms: float = 0.0

    # Throughput & end-to-end
    total_workload_time_ms: float = 0.0
    total_queries: int = 0
    queries_per_second: float = 0.0

    # Optimization overhead
    total_optimization_overhead_ms: float = 0.0
    net_speedup: float = 0.0  # (baseline_time - (system_time + overhead)) / baseline_time

    # Optimization quality
    hit_rate: float = 0.0          # fraction of promotions with positive measured gain
    total_promotions: int = 0
    total_rejections: int = 0
    total_rollbacks: int = 0

    # Regression analysis
    regression_severity: float = 0.0  # worst-case slowdown ratio
    win_count: int = 0                 # queries faster than baseline
    loss_count: int = 0                # queries slower than baseline

    # Adaptation
    adaptation_time_queries: int = 0   # queries until policy stabilizes after drift


def compute_latency_stats(latencies_ms: Sequence[float]) -> dict[str, float]:
    """Compute mean, median, p95, p99, geometric mean from a list of latencies."""
    if not latencies_ms:
        return {"mean": 0.0, "median": 0.0, "p95": 0.0, "p99": 0.0, "geo_mean": 0.0}

    sorted_lat = sorted(latencies_ms)
    n = len(sorted_lat)

    def percentile(p: float) -> float:
        idx = int(math.ceil(p / 100.0 * n)) - 1
        return sorted_lat[max(0, min(idx, n - 1))]

    mean = sum(sorted_lat) / n
    median = sorted_lat[n // 2]
    p95 = percentile(95)
    p99 = percentile(99)

    # Geometric mean (add 1 to avoid log(0))
    log_sum = sum(math.log(max(x, 1e-9)) for x in sorted_lat)
    geo_mean = math.exp(log_sum / n)

    return {"mean": mean, "median": median, "p95": p95, "p99": p99, "geo_mean": geo_mean}


def compute_net_speedup(
    baseline_total_ms: float,
    system_total_ms: float,
    optimization_overhead_ms: float,
) -> float:
    """
    Net speedup after accounting for optimization overhead.
    Net speedup = (baseline - (system + overhead)) / baseline
    Positive = improvement; negative = regression.
    """
    if baseline_total_ms <= 0:
        return 0.0
    return (baseline_total_ms - (system_total_ms + optimization_overhead_ms)) / baseline_total_ms


def compute_regret(chosen_latencies: Sequence[float], oracle_latencies: Sequence[float]) -> float:
    """
    Regret = average gap between chosen action latency and oracle (best available) latency.
    """
    if not chosen_latencies or not oracle_latencies:
        return 0.0
    pairs = zip(chosen_latencies, oracle_latencies)
    return sum(max(c - o, 0.0) for c, o in pairs) / len(chosen_latencies)


def compute_hit_rate(
    promotions: int, positive_promotions: int
) -> float:
    """Hit rate = fraction of promoted changes that produced positive measured gain."""
    if promotions == 0:
        return 0.0
    return positive_promotions / promotions


def compute_regression_severity(
    baseline_latencies: Sequence[float], system_latencies: Sequence[float]
) -> float:
    """
    Worst-case slowdown: max ratio of system/baseline across all queries.
    Values > 1.0 indicate regression.
    """
    if not baseline_latencies or not system_latencies:
        return 1.0
    ratios = [
        s / max(b, 1e-9)
        for b, s in zip(baseline_latencies, system_latencies)
    ]
    return max(ratios)
