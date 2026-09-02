"""Telemetry data models."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class QueryRecord(BaseModel):
    """A single observed query execution."""
    query_id: str
    query_text: str
    normalized_query: str
    plan_json: dict[str, Any] = Field(default_factory=dict)
    execution_time_ms: float
    planning_time_ms: float
    rows_returned: int
    rows_examined: int
    shared_blks_hit: int = 0
    shared_blks_read: int = 0
    temp_blks_written: int = 0
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    node_id: str = "primary"


class SystemMetrics(BaseModel):
    """OS-level system metrics at a point in time."""
    cpu_percent: float
    memory_percent: float
    disk_read_mb: float
    disk_write_mb: float
    network_sent_mb: float
    network_recv_mb: float
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    node_id: str = "primary"


class QueryPatternStats(BaseModel):
    """Aggregated statistics for a normalized query pattern."""
    pattern_id: str
    normalized_query: str
    query_text: str = ""
    execution_count: int
    avg_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    total_cost_ms: float
    frequency_per_min: float
    last_seen: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TelemetrySnapshot(BaseModel):
    """A complete telemetry snapshot at a point in time."""
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    recent_queries: list[QueryRecord] = Field(default_factory=list)
    system_metrics: SystemMetrics | None = None
    pattern_stats: list[QueryPatternStats] = Field(default_factory=list)
    pg_stat_statements: list[dict[str, Any]] = Field(default_factory=list)
