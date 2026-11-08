from experiments.job_sweep import JOB_ARMS, _result_hash


def test_job_sweep_has_native_and_distinct_plan_families():
    assert "native" in JOB_ARMS
    assert {"nested-loop", "hash-join", "merge-join"} <= set(JOB_ARMS)


def test_result_hash_is_deterministic():
    rows = [(1, "x"), (2, "y")]
    assert _result_hash(rows) == _result_hash(rows)
    assert _result_hash(rows) != _result_hash([(1, "x")])
