"""Fresh paired execution accounting; never treats failure as a completed sample."""
from math import isfinite


def compare(execute, horizon: int, optimization_ms: float) -> dict:
    """Measure fresh native/policy executions and charge optimization wall cost."""
    if (not isinstance(horizon, int) or isinstance(horizon, bool) or horizon < 1
            or not isinstance(optimization_ms, (int, float))
            or isinstance(optimization_ms, bool) or not isfinite(optimization_ms)
            or optimization_ms < 0):
        raise ValueError("invalid horizon or optimization cost")
    samples = []
    result = {"status": "incomplete", "samples": samples, "net_ms": None}
    reference = None
    for i in range(horizon):
        order = ("native", "policy") if i % 2 == 0 else ("policy", "native")
        for method in order:
            try:
                raw = execute(method, i)
            except Exception as exc:
                result["reason"] = "execution_error"
                samples.append({"method": method, "index": i, "status": "error",
                                "error_type": type(exc).__name__})
                return result
            if not isinstance(raw, dict):
                result["reason"] = "invalid_sample"
                return result
            sample = {**raw, "method": method, "index": i}
            samples.append(sample)
            wall = sample.get("wall_ms")
            if (sample.get("status") != "ok" or not isinstance(wall, (int, float))
                    or isinstance(wall, bool) or not isfinite(wall) or wall < 0
                    or not isinstance(sample.get("rows"), int) or sample["rows"] < 0
                    or not isinstance(sample.get("result_hash"), str)
                    or not sample["result_hash"]):
                result["reason"] = "invalid_sample"
                return result
            identity = sample["rows"], sample["result_hash"]
            if reference is None:
                reference = identity
            elif identity != reference:
                result["reason"] = "result_mismatch"
                return result
    native = sum(s["wall_ms"] for s in samples if s["method"] == "native")
    policy = sum(s["wall_ms"] for s in samples if s["method"] == "policy")
    result.update(status="complete", native_wall_ms=native, policy_wall_ms=policy,
                  optimization_ms=optimization_ms, net_ms=native - policy - optimization_ms)
    return result
