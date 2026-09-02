"""Prometheus metrics exporter for AdaptiveDB controller signals."""
from __future__ import annotations

import logging

from prometheus_client import Counter, Gauge, Histogram, start_http_server

logger = logging.getLogger(__name__)

# ── Controller signals ────────────────────────────────────────────────────
opportunities_detected = Counter(
    "adaptivedb_opportunities_detected_total",
    "Total number of optimization opportunities detected by the gate",
    ["layer"],
)

promotions_total = Counter(
    "adaptivedb_promotions_total",
    "Total number of candidates promoted to active policy",
)

rejections_total = Counter(
    "adaptivedb_rejections_total",
    "Total number of candidates rejected (net benefit below threshold or failed validation)",
    ["reason"],
)

rollbacks_total = Counter(
    "adaptivedb_rollbacks_total",
    "Total number of policy rollbacks triggered",
    ["trigger"],
)

drift_detections_total = Counter(
    "adaptivedb_drift_detections_total",
    "Total number of workload drift events detected",
)

# ── Query latency tracking ────────────────────────────────────────────────
workload_avg_latency_ms = Gauge(
    "adaptivedb_workload_avg_latency_ms",
    "Current average query latency observed across tracked patterns",
)

active_policies = Gauge(
    "adaptivedb_active_policies",
    "Number of currently active promoted policies",
)

# ── Optimization overhead ─────────────────────────────────────────────────
deep_loop_duration_seconds = Histogram(
    "adaptivedb_deep_loop_duration_seconds",
    "Duration of each deep optimization loop iteration",
    buckets=[0.1, 0.5, 1.0, 5.0, 10.0, 30.0, 60.0, 120.0],
)

shadow_validation_duration_seconds = Histogram(
    "adaptivedb_shadow_validation_duration_seconds",
    "Duration of shadow execution + correctness check per candidate",
    buckets=[0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 10.0, 30.0],
)

net_benefit_ratio = Histogram(
    "adaptivedb_net_benefit_ratio",
    "Net benefit ratio of promoted candidates (savings/baseline)",
    buckets=[0.0, 0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 2.0],
)


def start_exporter(port: int = 8000) -> None:
    """Start the Prometheus HTTP metrics server on the given port."""
    start_http_server(port)
    logger.info("Prometheus metrics exporter started on :%d", port)
