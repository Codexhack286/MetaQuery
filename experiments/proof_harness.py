"""Multi-trial proof harness math — mean/std/CI + break-even reps."""
from __future__ import annotations
import math

def summarize_trials(samples: list[float]) -> dict[str, float]:
    n = len(samples)
    if n == 0:
        raise ValueError("samples must be non-empty")
    mean = sum(samples) / n
    var = sum((x - mean) ** 2 for x in samples) / n if n > 1 else 0.0
    std = math.sqrt(var)
    se = std / math.sqrt(n) if n > 1 else 0.0
    margin = 1.96 * se
    return {"mean": mean, "std": std, "n": float(n), "ci95_low": mean - margin, "ci95_high": mean + margin}

def break_even_reps(validation_overhead_ms: float, saving_per_rep_ms: float) -> int:
    if saving_per_rep_ms <= 0:
        raise ValueError("saving_per_rep_ms must be positive")
    return int(math.ceil(validation_overhead_ms / saving_per_rep_ms))
