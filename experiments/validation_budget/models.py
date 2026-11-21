"""Serializable experimental protocol and raw measurement contracts."""
from dataclasses import asdict, dataclass, field
from math import isfinite
from pathlib import Path

METHODS = ("native", "static-fixed3", "fixed3", "fixed10", "budgeted")


@dataclass
class ExperimentConfig:
    methods: list[str] = field(default_factory=lambda: list(METHODS))
    fixture_paths: list[str] = field(default_factory=lambda: [
        "benchmarks/scan_selectivity/queries/sample.json",
        "benchmarks/join_crossover/queries/sample.json",
    ])
    seed: int = 42
    discovery_budget_ms: float = 2000.0
    reference_horizon: int = 100
    horizons: list[int] = field(default_factory=lambda: [20, 50, 100, 250, 500])
    confirmation_count: int = 10
    output: Path = Path("experiments/results/validation-budget/run-42")
    purpose: str = "evaluation"

    def __post_init__(self):
        self.output = Path(self.output)
        if self.purpose not in ("evaluation", "smoke"):
            raise ValueError("purpose must be evaluation or smoke")
        if not self.horizons or any(h < 1 for h in self.horizons):
            raise ValueError("horizons must be positive")
        if (not self.methods or len(set(self.methods)) != len(self.methods)
                or any(m not in METHODS for m in self.methods)):
            raise ValueError("unknown or duplicate methods")
        if self.reference_horizon < 1 or self.confirmation_count != 10:
            raise ValueError("reference horizon must be positive; confirmation is fixed at ten")
        if not isfinite(self.discovery_budget_ms) or self.discovery_budget_ms <= 0:
            raise ValueError("discovery budget must be finite and positive")

    def to_dict(self):
        return {**asdict(self), "output": str(self.output)}


@dataclass
class PairSample:
    native_ms: float = 0.0
    candidate_ms: float = 0.0
    pair_wall_ms: float = 0.0
    native_rows: int = 0
    candidate_rows: int = 0
    native_hash: str = ""
    candidate_hash: str = ""
    native_plan_hash: str = ""
    candidate_plan_hash: str = ""
    candidate_first: bool = False
    status: str = "ok"
    error: str = ""
    failed_arm: str = ""
    native_plan: dict = field(default_factory=dict)
    candidate_plan: dict = field(default_factory=dict)

    @property
    def correct(self):
        return (self.status == "ok" and bool(self.native_hash)
                and self.native_hash == self.candidate_hash
                and self.native_rows == self.candidate_rows)

    def to_dict(self):
        return {**asdict(self), "correct": self.correct}


def realized_net_ms(native_ms: list[float], execution_ms: list[float],
                    optimization_ms: float, horizon: int) -> float:
    if (horizon < 1 or min(len(native_ms), len(execution_ms)) < horizon
            or optimization_ms < 0 or not isfinite(optimization_ms)
            or any(not isfinite(x) or x < 0 for x in native_ms + execution_ms)):
        raise ValueError("invalid cost or incomplete execution prefix")
    return sum(native_ms[:horizon]) - sum(execution_ms[:horizon]) - optimization_ms
