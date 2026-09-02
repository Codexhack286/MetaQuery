"""Workload Classifier — maps a telemetry snapshot to a WorkloadRegime."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from adaptivedb.detector.models import WorkloadRegime, WorkloadState
from adaptivedb.telemetry.models import TelemetrySnapshot

if TYPE_CHECKING:
    from adaptivedb.config import Settings

logger = logging.getLogger(__name__)

# Thresholds for simple heuristic classification
_HEAVY_LATENCY_MS = 1000.0   # avg query latency above this → heavy
_COMPLEX_JOIN_FRAC = 0.3     # fraction of join-heavy queries above this → analytical complex


class WorkloadClassifier:
    """
    Classifies the current workload into a WorkloadRegime.

    Phase 1: simple rule-based classification from latency + query count.
    Phase 2 (TODO): trained classifier on plan features.
    """

    def __init__(self, settings: "Settings") -> None:
        self.settings = settings

    def classify(self, snapshot: TelemetrySnapshot) -> WorkloadState:
        """Classify snapshot → WorkloadState."""
        stats = snapshot.pattern_stats
        if not stats:
            return WorkloadState(regime=WorkloadRegime.UNKNOWN)

        total_queries = sum(s.execution_count for s in stats)
        avg_latency = (
            sum(s.avg_latency_ms * s.execution_count for s in stats) / total_queries
            if total_queries > 0 else 0.0
        )
        top_patterns = sorted(stats, key=lambda s: s.total_cost_ms, reverse=True)[:5]
        top_ids = [s.pattern_id for s in top_patterns]

        # Heuristic regime assignment
        if avg_latency < 50.0:
            regime = WorkloadRegime.OLTP_LIGHT
        elif avg_latency < _HEAVY_LATENCY_MS:
            regime = WorkloadRegime.OLTP_HEAVY
        elif avg_latency < 5000.0:
            regime = WorkloadRegime.ANALYTICAL_SIMPLE
        else:
            regime = WorkloadRegime.ANALYTICAL_COMPLEX

        state = WorkloadState(
            regime=regime,
            avg_query_latency_ms=avg_latency,
            total_query_count=total_queries,
            distinct_patterns=len(stats),
            top_pattern_ids=top_ids,
        )
        logger.debug("Workload classified: regime=%s avg_latency=%.1fms", regime.value, avg_latency)
        return state
