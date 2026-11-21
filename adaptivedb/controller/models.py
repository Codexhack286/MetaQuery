"""Controller (promotion/rollback) data models."""
from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum

from pydantic import BaseModel, Field


class PolicyStatus(str, Enum):
    ACTIVE = "active"
    ROLLED_BACK = "rolled_back"
    SUPERSEDED = "superseded"
    EXPIRED = "expired"


class PromotedPolicy(BaseModel):
    """A validated candidate that has been promoted to the active policy set."""
    policy_id: str
    opportunity_id: str
    candidate_id: str
    query_pattern_id: str
    hint_set_commands: list[str] = Field(default_factory=list)
    config_overrides: dict = Field(default_factory=dict)

    # Evidence
    shadow_speedup: float
    expected_latency_ms: float = 0.0
    runtime_reference_ms: float | None = None
    query_digest: str = ""
    expires_at: datetime | None = None
    estimated_net_benefit: float

    status: PolicyStatus = PolicyStatus.ACTIVE
    promoted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    rolled_back_at: datetime | None = None
    rollback_reason: str | None = None


class RollbackEvent(BaseModel):
    """Record of a policy rollback."""
    rollback_id: str
    policy_id: str
    trigger: str   # e.g. "regression_detected", "drift_detected", "manual"
    observed_latency_ms: float
    expected_latency_ms: float
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
