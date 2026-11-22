import pytest

from experiments.final_attempt.evaluation import schedule, summarize


def test_schedule_is_balanced_and_complete():
    rows = schedule(20, 52)
    assert len(rows) == 40
    assert rows[:4] == [(0, "native"), (0, "policy"), (1, "policy"), (1, "native")]
    assert schedule(100, 53)[:2] == [(0, "policy"), (0, "native")]


def samples():
    return [{"index": i, "method": m, "status": "ok", "rows": 1,
             "result_hash": "x", "wall_ms": 10 if m == "native" else 5}
            for i, m in schedule(20, 52)]


def test_full_cost_includes_acquisition_and_evaluation_overhead():
    result = summarize(samples(), (1, "x"), opportunity_ms=30, horizon=20,
                       seed=52, evaluation_wall_ms=320, promoted=True)
    assert result["gross_saving_ms"] == 100
    assert result["study_overhead_ms"] == 20
    assert result["net_study_ms"] == -250
    assert result["net_deployment_ms"] == 70


def test_wrong_result_or_missing_samples_is_unevaluable():
    data = samples()
    data[-1]["result_hash"] = "different"
    assert summarize(data, (1, "x"), 30, 20, 52, 320, True)["status"] == "unevaluable"
    assert summarize(data[:-1], (1, "x"), 30, 20, 52, 320, True)["status"] == "unevaluable"


def test_unpromoted_native_pair_noise_is_not_policy_gain():
    result = summarize(samples(), (1, "x"), 30, 20, 52, 320, False)
    assert result["status"] == "unpromoted"
    assert result["gross_saving_ms"] == 0
    assert result["net_deployment_ms"] == -30


def test_missing_evaluation_wall_cannot_become_free():
    with pytest.raises(ValueError):
        summarize(samples(), (1, "x"), 30, 20, 52, 299, True)
