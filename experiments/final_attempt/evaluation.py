"""Balanced paired samples and explicitly separated projected cost boundaries."""
import math

from .protocol import HORIZONS, SEEDS


def schedule(horizon: int, seed: int) -> list[tuple[int, str]]:
    if horizon not in HORIZONS or seed not in SEEDS:
        raise ValueError("horizon or seed outside protocol")
    return [(i, method) for i in range(horizon)
            for method in (("native", "policy") if (i + seed) % 2 == 0
                           else ("policy", "native"))]


def summarize(samples: list[dict], expected: tuple, opportunity_ms: float, horizon: int,
              seed: int, evaluation_wall_ms: float, promoted: bool) -> dict:
    """Return hypothetical future projections, not realized production profit."""
    for value in (opportunity_ms, evaluation_wall_ms):
        if (not isinstance(value, (int, float)) or isinstance(value, bool)
                or not math.isfinite(value) or value < 0):
            raise ValueError("invalid paid cost")
    if not isinstance(promoted, bool):
        raise ValueError("promotion must be explicit")
    order = schedule(horizon, seed)
    incomplete = {"status": "unevaluable", "net_deployment_ms": None,
                  "net_study_ms": None}
    if len(samples) != len(order):
        return incomplete
    for sample, (index, method) in zip(samples, order, strict=True):
        if (not isinstance(sample, dict) or sample.get("index") != index
                or sample.get("method") != method or sample.get("status") != "ok"
                or (sample.get("rows"), sample.get("result_hash")) != expected):
            return incomplete
        wall = sample.get("wall_ms")
        if (not isinstance(wall, (int, float)) or isinstance(wall, bool)
                or not math.isfinite(wall) or wall < 0):
            return incomplete
    native = sum(s["wall_ms"] for s in samples if s["method"] == "native")
    policy = sum(s["wall_ms"] for s in samples if s["method"] == "policy")
    if native + policy > evaluation_wall_ms + 0.001:
        raise ValueError("evaluation wall omits sample cost")
    gross = native - policy if promoted else 0.0
    return {
        "status": "evaluable" if promoted else "unpromoted",
        "native_wall_ms": native, "policy_wall_ms": policy, "gross_saving_ms": gross,
        "opportunity_ms": opportunity_ms, "evaluation_wall_ms": evaluation_wall_ms,
        "study_overhead_ms": max(0.0, evaluation_wall_ms - native - policy),
        "net_deployment_ms": gross - opportunity_ms,
        "net_study_ms": gross - opportunity_ms - evaluation_wall_ms,
    }
