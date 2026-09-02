"""Cost/benefit model data models."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class PlanFeatures(BaseModel):
    """Feature vector extracted from a query plan + telemetry for the cost model."""
    query_pattern_id: str
    plan_type: str            # e.g. "SeqScan", "IndexScan", "HashJoin"
    estimated_rows: float
    estimated_cost: float
    actual_rows: float = 0.0
    actual_cost_ms: float = 0.0
    num_joins: int = 0
    num_aggregations: int = 0
    num_sorts: int = 0
    has_nested_loop: bool = False
    has_hash_join: bool = False
    has_merge_join: bool = False
    shared_blks_hit_ratio: float = 0.0
    temp_blks_used: bool = False
    cpu_percent_at_time: float = 0.0
    memory_percent_at_time: float = 0.0
    extra: dict[str, Any] = Field(default_factory=dict)


class BenefitPrediction(BaseModel):
    """Predicted relative benefit for applying a candidate change."""
    opportunity_id: str
    candidate_id: str
    delta_latency_ms: float          # negative = improvement
    delta_cpu_percent: float
    delta_memory_mb: float
    delta_network_mb: float
    confidence: float                # 0–1, calibrated
    confidence_interval_low: float
    confidence_interval_high: float
    model_version: str = "v0.1"
    predicted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
