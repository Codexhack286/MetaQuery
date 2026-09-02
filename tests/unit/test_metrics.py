"""Unit tests for analysis metrics computation."""
from __future__ import annotations

import math
import pytest

from analysis.metrics import (
    compute_hit_rate,
    compute_latency_stats,
    compute_net_speedup,
    compute_regret,
    compute_regression_severity,
)


def test_latency_stats_basic():
    latencies = [100.0, 200.0, 300.0, 400.0, 500.0]
    stats = compute_latency_stats(latencies)
    assert stats["mean"] == pytest.approx(300.0)
    assert stats["median"] == 300.0
    assert stats["p95"] == 500.0
    assert stats["geo_mean"] == pytest.approx(math.exp(sum(math.log(x) for x in latencies) / 5))


def test_latency_stats_empty():
    stats = compute_latency_stats([])
    assert all(v == 0.0 for v in stats.values())


def test_net_speedup_positive():
    speedup = compute_net_speedup(
        baseline_total_ms=1000.0,
        system_total_ms=800.0,
        optimization_overhead_ms=50.0,
    )
    # (1000 - (800 + 50)) / 1000 = 0.15
    assert speedup == pytest.approx(0.15)


def test_net_speedup_negative_when_overhead_large():
    speedup = compute_net_speedup(
        baseline_total_ms=1000.0,
        system_total_ms=900.0,
        optimization_overhead_ms=200.0,
    )
    assert speedup < 0.0  # overhead cancels gains


def test_regret_zero_when_optimal():
    regret = compute_regret([100.0, 200.0, 300.0], [100.0, 200.0, 300.0])
    assert regret == pytest.approx(0.0)


def test_regret_positive_when_suboptimal():
    regret = compute_regret([200.0, 300.0], [100.0, 200.0])
    assert regret == pytest.approx(100.0)


def test_hit_rate():
    assert compute_hit_rate(10, 7) == pytest.approx(0.7)
    assert compute_hit_rate(0, 0) == 0.0


def test_regression_severity_no_regression():
    severity = compute_regression_severity([100.0, 200.0], [90.0, 180.0])
    assert severity < 1.0


def test_regression_severity_with_regression():
    severity = compute_regression_severity([100.0, 200.0], [120.0, 200.0])
    assert severity == pytest.approx(1.2)
