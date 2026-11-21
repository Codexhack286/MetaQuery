from experiments.challenger.evaluation import compare


def test_comparison_balances_order_and_charges_full_optimization_cost():
    calls = []

    def execute(method, index):
        calls.append((method, index))
        return {"status": "ok", "rows": 1, "result_hash": "x",
                "wall_ms": 100 if method == "native" else 60}

    result = compare(execute, horizon=4, optimization_ms=50)
    assert calls == [("native", 0), ("policy", 0), ("policy", 1), ("native", 1),
                     ("native", 2), ("policy", 2), ("policy", 3), ("native", 3)]
    assert result["status"] == "complete"
    assert result["net_ms"] == 110


def test_comparison_preserves_failure_and_refuses_incomplete_net():
    def execute(method, index):
        if method == "policy" and index == 1:
            return {"status": "timeout", "wall_ms": 500}
        return {"status": "ok", "rows": 1, "result_hash": "x", "wall_ms": 100}

    result = compare(execute, horizon=3, optimization_ms=10)
    assert result["status"] == "incomplete"
    assert result["net_ms"] is None
    assert result["samples"][-1]["status"] == "timeout"


def test_comparison_rejects_mismatching_results():
    def execute(method, index):
        return {"status": "ok", "rows": 1, "result_hash": method, "wall_ms": 10}

    result = compare(execute, horizon=1, optimization_ms=2)
    assert result["status"] == "incomplete"
    assert result["reason"] == "result_mismatch"
    assert result["net_ms"] is None
