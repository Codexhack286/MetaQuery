"""Knowledge base data models."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class KBEntry(BaseModel):
    """A knowledge base record mapping workload conditions → policy."""
    entry_id: str
    query_pattern_id: str
    workload_regime: str
    policy_id: str
    hint_set_commands: list[str] = Field(default_factory=list)
    config_overrides: dict[str, Any] = Field(default_factory=dict)

    observed_speedup: float
    confidence: float
    times_applied: int = 0
    times_regressed: int = 0

    is_stale: bool = False
    stale_reason: str | None = None

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_applied_at: datetime | None = None
    invalidated_at: datetime | None = None
