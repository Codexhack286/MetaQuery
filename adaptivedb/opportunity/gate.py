"""
Optimization Opportunity Gate.

Phase 1: rule-based gate using frequency + latency thresholds.
Phase 2: ML gate using XGBoost trained on historical optimization outcomes.

The gate implements:
  Expected Net Benefit = P(improvement) × expected_future_savings
                         − optimization_cost − risk_penalty

Reference: PRD §4.2 — Optimization Opportunity Detector.
"""
from __future__ import annotations

import logging
import uuid
from typing import TYPE_CHECKING

from adaptivedb.config import OpportunityGateMode
from adaptivedb.opportunity.models import Opportunity, OptimizationLayer
from adaptivedb.telemetry.models import TelemetrySnapshot

if TYPE_CHECKING:
    from adaptivedb.config import Settings

logger = logging.getLogger(__name__)


class OpportunityGate:
    """
    Decides which query patterns are worth deep optimization.

    Returns a list of Opportunity objects for the deep loop to process.
    """

    def __init__(self, settings: "Settings") -> None:
        self.settings = settings
        self._ml_gate = None  # lazy-initialized if mode == ML

    async def evaluate(self, snapshot: TelemetrySnapshot) -> list[Opportunity]:
        """Evaluate the snapshot and return detected opportunities."""
        mode = self.settings.gate.mode
        if mode == OpportunityGateMode.RULE_BASED:
            return self._rule_based_gate(snapshot)
        elif mode == OpportunityGateMode.ML:
            return await self._ml_gate_evaluate(snapshot)
        else:
            raise ValueError(f"Unknown gate mode: {mode}")

    # ── Rule-based Gate ───────────────────────────────────────────────────

    def _rule_based_gate(self, snapshot: TelemetrySnapshot) -> list[Opportunity]:
        """
        Simple threshold gate:
          - frequency_per_min >= GATE_FREQUENCY_THRESHOLD  (frequent enough to matter)
          - avg_latency_ms >= GATE_LATENCY_THRESHOLD_MS    (slow enough to be worth improving)

        This is the baseline policy from PRD §4.2:
        "compare against: optimize only repeated queries above a frequency/latency threshold"
        """
        freq_thresh = self.settings.gate.frequency_threshold
        latency_thresh = self.settings.gate.latency_threshold_ms

        opportunities: list[Opportunity] = []
        for stats in snapshot.pattern_stats:
            if (
                stats.frequency_per_min >= freq_thresh
                and stats.avg_latency_ms >= latency_thresh
            ):
                # Rough net benefit estimate for the rule-based gate
                # (rough heuristic; replaced by learned estimator in deep loop)
                estimated_savings = stats.avg_latency_ms * 0.2  # assume 20% possible gain
                estimated_cost = 100.0  # ms overhead of search + shadow

                opp = Opportunity(
                    opportunity_id=str(uuid.uuid4()),
                    query_pattern_id=stats.pattern_id,
                    normalized_query=stats.query_text or stats.normalized_query,
                    target_layer=OptimizationLayer.QUERY_HINTS,
                    avg_latency_ms=stats.avg_latency_ms,
                    frequency_per_min=stats.frequency_per_min,
                    estimated_savings_ms=estimated_savings,
                    estimated_optimization_cost_ms=estimated_cost,
                    expected_net_benefit=(estimated_savings - estimated_cost) / max(stats.avg_latency_ms, 1.0),
                )
                opportunities.append(opp)

        logger.debug(
            "Rule-based gate: %d patterns evaluated, %d opportunities.",
            len(snapshot.pattern_stats),
            len(opportunities),
        )
        return opportunities

    # ── ML Gate (stub — Phase 2) ──────────────────────────────────────────

    async def _ml_gate_evaluate(self, snapshot: TelemetrySnapshot) -> list[Opportunity]:
        """
        ML-based gate using a trained XGBoost model.
        Input features: frequency, latency, plan instability, recurrence, drift signal, etc.
        Output: predicted P(net_benefit > 0) for each pattern.

        TODO: implement feature extraction + model loading.
        """
        raise NotImplementedError(
            "ML gate is not yet implemented. Set OPPORTUNITY_GATE_MODE=rule_based to use "
            "the rule-based gate. See adaptivedb/opportunity/gate.py for the stub."
        )
