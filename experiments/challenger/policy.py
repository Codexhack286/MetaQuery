"""Conservative, deterministic decision rules for a single challenger."""
from math import isfinite

from experiments.validation_budget.models import PairSample


def _nonnegative(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and (
        isfinite(value) and value >= 0
    )


def choose_challenger(native_hash: str, plans: list[dict]) -> str | None:
    """Choose the lowest estimated-cost distinct plan; ties retain input order."""
    if not native_hash:
        return None
    eligible = []
    for plan in plans:
        name = plan.get("name")
        plan_hash = plan.get("plan_hash")
        if (isinstance(name, str) and name and isinstance(plan_hash, str)
                and plan_hash and plan_hash != native_hash
                and _nonnegative(plan.get("cost"))):
            eligible.append((plan["cost"], name))
    return min(eligible, key=lambda item: item[0])[1] if eligible else None


def trial_budget(native_ms: float, horizon: int, spent_ms: float, cap_ms: float) -> float:
    """Upper-bound additional expense using a 100% hypothetical saving."""
    if (not _nonnegative(native_ms) or not _nonnegative(spent_ms)
            or not _nonnegative(cap_ms) or not isinstance(horizon, int)
            or isinstance(horizon, bool) or horizon < 1):
        return 0.0
    return max(0.0, min(cap_ms, native_ms * horizon - spent_ms))


def decide(samples: list[PairSample], spent_ms: float, horizon: int,
           total_budget_ms: float) -> dict:
    """Require three correct, stable, improving pairs and positive projected net.

    The minimum observed saving is a conservative descriptive estimate, not a
    confidence bound. `spent_ms` includes all admission and search expense.
    """
    def reject(reason: str) -> dict:
        return {"accepted": False, "reason": reason, "saving_ms": None}

    if (not _nonnegative(spent_ms) or not _nonnegative(total_budget_ms)
            or not isinstance(horizon, int) or isinstance(horizon, bool) or horizon < 1):
        return reject("invalid_cost")
    if spent_ms >= total_budget_ms:
        return reject("budget_exhausted")
    if len(samples) != 3:
        return reject("incomplete")
    if any(not s.correct or not _nonnegative(s.native_ms)
           or not _nonnegative(s.candidate_ms) for s in samples):
        return reject("invalid_sample")
    if len({(s.native_rows, s.native_hash) for s in samples}) != 1:
        return reject("unstable_reference")
    saving = min(s.native_ms - s.candidate_ms for s in samples)
    if saving <= 0 or saving * horizon <= spent_ms:
        return reject("nonpositive_net")
    return {"accepted": True, "reason": "positive_net", "saving_ms": saving}
