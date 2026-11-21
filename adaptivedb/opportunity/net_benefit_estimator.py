"""
Net Benefit Estimator.

Computes:
  Expected Net Benefit = P(improvement) × expected_future_savings
                         − optimization_cost − risk_penalty

Reference: PRD §4.2, §4.3.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from adaptivedb.opportunity.models import NetBenefitEstimate, Opportunity

if TYPE_CHECKING:
    from adaptivedb.config import Settings

logger = logging.getLogger(__name__)

# Tunable risk penalty factor (fraction of baseline latency)
_RISK_PENALTY_FACTOR = 0.05


class NetBenefitEstimator:
    """
    Computes the expected net benefit of applying a candidate to an opportunity.

    Phase 1: Uses the cost model's BenefitPrediction to fill in the formula.
    Reports confidence intervals rather than point estimates.

    Note: the actual latency numbers come from the shadow executor;
    this estimator is called BEFORE shadow validation to rank candidates
    and filter below-threshold ones early.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def estimate(
        self,
        opportunity: Opportunity,
        candidate_id: str,
        predicted_delta_latency_ms: float,
        predicted_confidence: float,
        optimization_cost_ms: float,
    ) -> NetBenefitEstimate:
        """
        Compute net benefit estimate from model prediction + optimization cost.

        Args:
            opportunity: the detected optimization opportunity
            predicted_delta_latency_ms: model-predicted latency change (negative = improvement)
            predicted_confidence: model confidence [0–1]
            optimization_cost_ms: estimated cost of search + shadow (ms)
        """
        baseline_ms = max(opportunity.avg_latency_ms, 1.0)

        # P(improvement) ≈ confidence when delta < 0, else (1 - confidence)
        prob_improvement = predicted_confidence if predicted_delta_latency_ms < 0 else (1.0 - predicted_confidence)

        repetitions = max(1, self.settings.controller.expected_repetitions)
        expected_savings = prob_improvement * max(-predicted_delta_latency_ms, 0) * repetitions
        risk_penalty = _RISK_PENALTY_FACTOR * baseline_ms

        net_benefit = (expected_savings - optimization_cost_ms - risk_penalty) / (baseline_ms * repetitions)
        ci_margin = (1.0 - predicted_confidence) * abs(predicted_delta_latency_ms) / baseline_ms

        return NetBenefitEstimate(
            opportunity_id=opportunity.opportunity_id,
            candidate_id=candidate_id,
            prob_improvement=prob_improvement,
            expected_savings_ms=expected_savings,
            optimization_cost_ms=optimization_cost_ms,
            risk_penalty_ms=risk_penalty,
            expected_net_benefit=net_benefit,
            confidence_interval_low=net_benefit - ci_margin,
            confidence_interval_high=net_benefit + ci_margin,
        )
