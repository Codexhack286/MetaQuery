"""Experimental orchestration; caller owns hard deadlines and DB cleanup."""
from math import isfinite
from time import perf_counter

from .policy import choose_challenger, decide


def optimize(run, candidates: list[str], horizon: int, cap_ms: float,
             now_ms=lambda: perf_counter() * 1000, observe=None) -> dict:
    """Run one admission, plan comparison, then up to three paired trials.

    `run(kind, name, remaining_ms)` must enforce its own client deadline,
    verify database quiescence, and return a status; a timed-out or unverified
    operation is never promoted. No operation here enforces a deadline itself.
    """
    if (not isinstance(horizon, int) or isinstance(horizon, bool) or horizon < 1
            or not isinstance(cap_ms, (int, float)) or not isfinite(cap_ms) or cap_ms <= 0
            or not candidates or len(set(candidates)) != len(candidates)
            or any(not isinstance(c, str) or not c for c in candidates)):
        raise ValueError("invalid experiment settings")
    start = now_ms()
    limit = cap_ms
    events = []
    result = {"status": "incomplete", "selected": None, "events": events, "cost_ms": 0.0}

    def elapsed():
        return max(0.0, now_ms() - start)

    def invoke(kind, name=None):
        remaining = limit - elapsed()
        if remaining <= 0:
            return None, "budget_exhausted"
        if observe:
            observe({"phase": "start", "kind": kind, "name": name})
        remaining = limit - elapsed()
        if remaining <= 0:
            return None, "budget_exhausted"
        try:
            response = run(kind, name, remaining)
        except Exception as exc:
            event = {"kind": kind, "name": name, "status": "error",
                     "error_type": type(exc).__name__}
            events.append(event)
            if observe:
                observe({"phase": "end", **event})
            return None, "error"
        if not isinstance(response, dict):
            return None, "invalid_response"
        event = {"kind": kind, "name": name, **response}
        if "sample" in event:
            event["sample"] = event["sample"].to_dict()
        events.append(event)
        if observe:
            observe({"phase": "end", **event})
        if elapsed() >= limit:
            return None, "budget_exhausted"
        if response.get("status") != "ok":
            return None, response.get("status", "invalid_response")
        return response, None

    def finish(status):
        result["status"] = status
        result["cost_ms"] = elapsed()
        return result

    admission, error = invoke("admission")
    if error:
        return finish(error)
    native_ms = admission.get("query_ms")
    reference = admission.get("rows"), admission.get("result_hash")
    if (not isinstance(native_ms, (int, float)) or not isfinite(native_ms)
            or native_ms <= 0 or not isinstance(reference[0], int)
            or reference[0] < 0 or not isinstance(reference[1], str) or not reference[1]):
        return finish("invalid_admission")
    limit = min(cap_ms, native_ms * horizon)
    native, error = invoke("plan")
    if error:
        return finish(error)
    native_hash = native.get("plan_hash")
    if not isinstance(native_hash, str) or not native_hash:
        return finish("invalid_plan")
    plans = []
    for name in candidates:
        plan, error = invoke("plan", name)
        if error:
            return finish(error)
        plans.append({**plan, "name": name})
    selected = choose_challenger(native_hash, plans)
    if selected is None:
        return finish("no_distinct_plan")
    samples = []
    for _ in range(3):
        observation, error = invoke("pair", selected)
        if error:
            return finish(error)
        sample = observation.get("sample")
        if sample is None or not sample.correct:
            return finish("invalid_sample")
        if (sample.native_rows, sample.native_hash) != reference:
            return finish("reference_mismatch")
        samples.append(sample)
    decision = decide(samples, elapsed(), horizon, limit)
    result["decision"] = decision
    if decision["accepted"]:
        result["selected"] = selected
        return finish("accepted")
    return finish(decision["reason"])
