"""Contracts for the experimental single-challenger decision."""
from experiments.challenger.policy import choose_challenger, decide, trial_budget
from experiments.validation_budget.models import PairSample


def pair(native=100.0, candidate=50.0, digest="a"):
    return PairSample(native_ms=native, candidate_ms=candidate,
                      native_rows=1, candidate_rows=1,
                      native_hash=digest, candidate_hash=digest)


def test_choose_first_distinct_valid_plan():
    plans = [
        {"name": "same", "plan_hash": "native", "cost": 1.0},
        {"name": "bad", "plan_hash": "", "cost": 0.1},
        {"name": "different", "plan_hash": "other", "cost": 5.0},
    ]
    assert choose_challenger("native", plans) == "different"
    assert choose_challenger("", plans) is None
    assert choose_challenger("native", plans[:1]) is None


def test_choose_lowest_estimated_cost_of_distinct_plans():
    plans = [
        {"name": "merge", "plan_hash": "m", "cost": 37772},
        {"name": "loop", "plan_hash": "l", "cost": 27572},
        {"name": "same", "plan_hash": "native", "cost": 1},
    ]
    assert choose_challenger("native", plans) == "loop"


def test_trial_budget_includes_admission_and_caps_spend():
    assert trial_budget(100.0, 20, 300.0, 500.0) == 500.0
    assert trial_budget(100.0, 20, 2100.0, 500.0) == 0.0
    assert trial_budget(float("nan"), 20, 0, 500) == 0.0


def test_decision_requires_correct_complete_pairs_and_positive_net():
    samples = [pair(), pair(100, 60), pair(100, 55)]
    assert decide(samples, 100, 20, 1000)["accepted"]
    assert not decide(samples[:2], 100, 20, 1000)["accepted"]
    assert not decide(samples, 1000, 20, 1000)["accepted"]
    assert not decide(samples, 1000, 20, 999)["accepted"]
    samples[-1].candidate_hash = "different"
    assert not decide(samples, 100, 20, 1000)["accepted"]


def test_decision_rejects_unstable_or_nonfinite_measurements():
    assert not decide([pair(), pair(digest="b"), pair()], 1, 20, 1000)["accepted"]
    assert not decide([pair(), pair(float("nan")), pair()], 1, 20, 1000)["accepted"]
    assert not decide([pair(), pair(), pair()], float("nan"), 20, 1000)["accepted"]
