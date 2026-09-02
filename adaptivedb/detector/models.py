"""Workload & drift detection data models."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


class WorkloadRegime(str, Enum):
    """High-level workload classification."""
    OLTP_LIGHT = "oltp_light"
    OLTP_HEAVY = "oltp_heavy"
    ANALYTICAL_SIMPLE = "analytical_simple"
    ANALYTICAL_COMPLEX = "analytical_complex"
    MIXED = "mixed"
    UNKNOWN = "unknown"


class WorkloadState(BaseModel):
    """Classified workload state derived from a telemetry snapshot."""
    regime: WorkloadRegime = WorkloadRegime.UNKNOWN
    avg_query_latency_ms: float = 0.0
    total_query_count: int = 0
    distinct_patterns: int = 0
    top_pattern_ids: list[str] = Field(default_factory=list)
    join_heavy_fraction: float = 0.0   # fraction of queries with many joins
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DriftSignal(BaseModel):
    """Result of a drift detection check."""
    is_drift_detected: bool = False
    previous_regime: WorkloadRegime = WorkloadRegime.UNKNOWN
    new_regime: WorkloadRegime = WorkloadRegime.UNKNOWN
    severity: float = 0.0      # 0.0 – 1.0; 1.0 = maximal drift
    drifted_metrics: list[str] = Field(default_factory=list)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
