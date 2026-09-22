"""Unit tests for the heuristic validation gate."""
from __future__ import annotations

from experiments.baselines.heuristic_adaptive import gate_for_validation


def test_gate_skips_when_expected_savings_do_not_cover_budget():
    should_validate, reason = gate_for_validation(15.0, 20, 0.0, 5.0, 0.05, 50.0)

    assert should_validate is False
    assert reason == "expected_savings_below_validation_budget"


def test_gate_allows_expensive_recurring_query():
    should_validate, reason = gate_for_validation(100.0, 20, 50.0, 5.0, 0.05, 50.0)

    assert should_validate is True
    assert reason is None


def test_run_sweep_trials_param_exists(tmp_path):
    import inspect

    from experiments.join_sweep import run_sweep

    sig = inspect.signature(run_sweep)
    assert "trials" in sig.parameters
    assert sig.parameters["trials"].default == 1