from experiments.proof_harness import summarize_trials, break_even_reps

def test_summarize_trials_mean_std():
    out = summarize_trials([36.6, 35.4, 34.7])
    assert round(out["mean"], 2) == 35.57
    assert out["n"] == 3
    assert out["std"] > 0.5
    assert out["ci95_low"] < out["mean"] < out["ci95_high"]

def test_break_even_reps():
    assert break_even_reps(300.0, 27.0) == 12
    assert break_even_reps(290.0, 26.5) == 11
