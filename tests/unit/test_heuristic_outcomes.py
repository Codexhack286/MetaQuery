"""Unit tests for explicit candidate outcome fields."""
from __future__ import annotations

from experiments.baselines.heuristic_adaptive import _PLAN_COST_MARGIN


def test_plan_cost_margin_is_conservative():
    assert _PLAN_COST_MARGIN < 1.0