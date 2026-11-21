"""Predeclared engineering screens, not sequential confidence guarantees."""
from statistics import median

from .models import ExperimentConfig, PairSample


def static_admits(native_samples: list[float]) -> bool:
    return median(native_samples) >= 50.0


def _reason(samples, method, config):
    if any(not sample.correct for sample in samples):
        return "invalid_sample"
    limit = 3 if method in ("fixed3", "static-fixed3") else 10
    if method == "budgeted" and len(samples) >= 3:
        savings = [s.native_ms - s.candidate_ms for s in samples]
        center = median(savings)
        mad = median(abs(s - center) for s in savings)
        upper = center + 2 * mad
        if upper <= 0:
            return "nonpositive_upper_heuristic"
        if config.reference_horizon * upper <= median(s.pair_wall_ms for s in samples):
            return "unaffordable_upper_heuristic"
    return "sample_limit" if len(samples) >= limit else ""


def next_action(samples_by_candidate: dict[str, list[PairSample]], elapsed_ms: float,
                config: ExperimentConfig, method: str = "budgeted") -> dict:
    reasons = {name: _reason(samples, method, config)
               for name, samples in samples_by_candidate.items()}
    if elapsed_ms >= config.discovery_budget_ms:
        return {"candidate": None, "reason": "discovery_budget", "reasons": reasons}
    eligible = [name for name in samples_by_candidate if not reasons[name]]
    candidate = min(eligible, key=lambda name: len(samples_by_candidate[name])) if eligible else None
    return {"candidate": candidate, "reason": "measure" if candidate else "exhausted",
            "reasons": reasons}


def select_candidate(samples_by_candidate: dict[str, list[PairSample]],
                     method: str = "fixed3", config: ExperimentConfig | None = None) -> str | None:
    config = config or ExperimentConfig()
    eligible = [
        name for name, samples in samples_by_candidate.items()
        if len(samples) >= 3 and _reason(samples, method, config) in ("", "sample_limit")
    ]
    return min(eligible, key=lambda name: (
        -median(s.native_ms - s.candidate_ms for s in samples_by_candidate[name]), name
    )) if eligible else None


def confirm(samples: list[PairSample], search_cost_ms: float, reference_horizon: int) -> dict:
    reasons = []
    if len(samples) != 10:
        reasons.append("confirmation_count")
    if not samples or any(not s.correct for s in samples):
        reasons.append("incorrect_sample")
    if len({(s.native_hash, s.native_rows) for s in samples}) != 1:
        reasons.append("unstable_baseline")
    wins = sum(s.native_ms > s.candidate_ms for s in samples)
    if wins < 9:
        reasons.append("fewer_than_nine_wins")
    native = median(s.native_ms for s in samples) if samples else 0
    candidate = median(s.candidate_ms for s in samples) if samples else 0
    saving = native - candidate
    if native <= 0 or saving / native <= .05:
        reasons.append("effect_not_above_five_percent")
    if saving * reference_horizon <= search_cost_ms:
        reasons.append("nonpositive_projected_net")
    return {"accepted": not reasons, "reasons": reasons, "wins": wins,
            "saving_ms": saving, "projected_net_ms": saving * reference_horizon - search_cost_ms}
