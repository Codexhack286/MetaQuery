"""Shadow validation data models."""
from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class ValidationStatus(StrEnum):
    PENDING = "pending"

    RUNNING = "running"
    PASSED = "passed"
    FAILED_CORRECTNESS = "failed_correctness"
    FAILED_TIMEOUT = "failed_timeout"
    FAILED_ERROR = "failed_error"


class ValidationResult(BaseModel):
    """Result from running a candidate on the shadow database."""
    validation_id: str
    opportunity_id: str
    candidate_id: str
    status: ValidationStatus = ValidationStatus.PENDING

    # Baseline (native optimizer)
    baseline_latency_ms: float = 0.0
    baseline_rows: int = 0
    baseline_result_hash: str = ""
    baseline_plan_hash: str = ""

    # Shadow (candidate)
    shadow_latency_ms: float = 0.0
    shadow_rows: int = 0
    shadow_result_hash: str = ""
    shadow_plan_hash: str = ""

    # Derived
    measured_speedup: float = 0.0   # (baseline − shadow) / baseline
    is_correct: bool = False
    is_same_plan: bool = False
    correctness_notes: str = ""

    # Overhead of the validation itself
    validation_overhead_ms: float = 0.0

    error_message: str | None = None
    validated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
