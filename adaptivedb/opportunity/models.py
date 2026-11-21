"""Optimization opportunity data models."""
from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum

from pydantic import BaseModel, Field


class OptimizationLayer(str, Enum):
    """Which optimization layer a candidate targets (Phase 1-4 from PRD §4.4)."""
    QUERY_HINTS = "query_hints"          # Phase 1: optimizer hints / plan alternatives
    EXECUTION_CONFIG = "execution_config"  # Phase 2: parallelism, work_mem, etc.
    DATA_PLACEMENT = "data_placement"    # Phase 3: replication / partitioning
    JOINT = "joint"                      # Phase 4: multi-objective (deferred)


class Opportunity(BaseModel):
    """A detected optimization opportunity for a query pattern."""
    opportunity_id: str
    query_pattern_id: str
    normalized_query: str
    parameters: list | None = None
    target_layer: OptimizationLayer = OptimizationLayer.QUERY_HINTS
    avg_latency_ms: float
    frequency_per_min: float
    estimated_savings_ms: float = 0.0
    estimated_optimization_cost_ms: float = 0.0
    expected_net_benefit: float = 0.0  # (savings − cost) / baseline
    confidence: float = 0.0            # 0–1
    detected_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class NetBenefitEstimate(BaseModel):
    """
    Result of the net-benefit estimator.
    Net benefit = P(improvement) × expected_future_savings − optimization_cost − risk_penalty
    """
    opportunity_id: str
    candidate_id: str
    prob_improvement: float
    expected_savings_ms: float
    optimization_cost_ms: float
    risk_penalty_ms: float
    expected_net_benefit: float
    confidence_interval_low: float
    confidence_interval_high: float
    estimated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
