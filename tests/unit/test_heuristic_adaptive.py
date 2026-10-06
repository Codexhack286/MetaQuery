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


def test_estimate_plan_full_matches_wrapper():
    import inspect

    from experiments.baselines import heuristic_adaptive as ha

    sig = inspect.signature(ha._estimate_plan_full)
    assert list(sig.parameters) == ["conn", "sql", "hint_set"]
    assert sig.parameters["hint_set"].default is None


def test_compact_plan_features_shape():
    from experiments.plan_capture import compact_plan_features

    root = {
        "Node Type": "Nested Loop",
        "Plan Rows": 100,
        "Plans": [
            {"Node Type": "Seq Scan", "Plan Rows": 10, "Plans": []},
            {"Node Type": "Index Scan", "Plan Rows": 5, "Plans": []},
        ],
    }
    feats = compact_plan_features("test:1", root)
    assert feats["plan_num_joins"] == 1
    assert feats["plan_has_nestloop"] is True
    assert feats["plan_has_hashjoin"] is False
    assert feats["plan_est_rows"] == 100
    assert feats["plan_num_aggs"] == 0
    assert feats["plan_num_sorts"] == 0