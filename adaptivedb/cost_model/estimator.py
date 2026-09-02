"""
Cost/Benefit Estimator — Learned relative benefit model.

Phase 1: simple heuristic estimator based on plan features.
Phase 2: XGBoost / LightGBM trained on execution traces.

Input:  query pattern + current plan features + runtime state + candidate change
Output: Δlatency, ΔCPU, Δmemory, Δnetwork, confidence

Reference: PRD §4.3.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from adaptivedb.cost_model.models import BenefitPrediction
from adaptivedb.opportunity.models import Opportunity

if TYPE_CHECKING:
    from adaptivedb.candidate_search.models import Candidate
    from adaptivedb.config import Settings

logger = logging.getLogger(__name__)


class CostBenefitEstimator:
    """
    Wraps the learned cost/benefit model.
    Exposes a single `estimate(opportunity, candidate)` interface used by the orchestrator.
    """

    def __init__(self, settings: "Settings") -> None:
        self.settings = settings
        self._model = None          # XGBoost / LightGBM model (loaded on first use)
        self._model_version = "v0.1-heuristic"
        logger.info("CostBenefitEstimator initialized (mode: %s).", self._model_version)

    async def estimate(self, opportunity: Opportunity, candidate: "Candidate") -> "NetBenefitEstimateWithPrediction":
        """
        Estimate the net benefit of applying `candidate` to `opportunity`.

        Returns a NetBenefitEstimate (from opportunity.models) with prediction fields.
        """
        from adaptivedb.opportunity.models import NetBenefitEstimate
        from adaptivedb.opportunity.net_benefit_estimator import NetBenefitEstimator

        # Get raw prediction (delta latency, confidence)
        prediction = await self._predict(opportunity, candidate)

        # Translate into net benefit estimate
        estimator = NetBenefitEstimator(self.settings)
        net_benefit = estimator.estimate(
            opportunity=opportunity,
            predicted_delta_latency_ms=prediction.delta_latency_ms,
            predicted_confidence=prediction.confidence,
            optimization_cost_ms=opportunity.estimated_optimization_cost_ms,
        )
        return net_benefit

    async def _predict(self, opportunity: Opportunity, candidate: "Candidate") -> BenefitPrediction:
        """
        Predict latency/resource delta for a candidate.
        Phase 1: heuristic placeholder.
        Phase 2: XGBoost trained on collected traces.
        """
        # Heuristic: assume hash join hints save ~15% latency with moderate confidence
        # In Phase 2, this is replaced by feature extraction + model inference
        return BenefitPrediction(
            opportunity_id=opportunity.opportunity_id,
            candidate_id=candidate.candidate_id,
            delta_latency_ms=-opportunity.avg_latency_ms * 0.15,   # 15% improvement guess
            delta_cpu_percent=-2.0,
            delta_memory_mb=0.0,
            delta_network_mb=0.0,
            confidence=0.4,   # low confidence for heuristic mode
            confidence_interval_low=-opportunity.avg_latency_ms * 0.30,
            confidence_interval_high=opportunity.avg_latency_ms * 0.05,
            model_version=self._model_version,
        )

    def fit(self, training_data) -> None:
        """
        Train (or retrain) the cost model on collected execution traces.
        TODO: implement XGBoost training pipeline.
        """
        raise NotImplementedError("Model training not yet implemented. See cost_model/estimator.py.")

    def save(self, path: str) -> None:
        """Persist the trained model to disk."""
        raise NotImplementedError

    def load(self, path: str) -> None:
        """Load a pre-trained model from disk."""
        raise NotImplementedError
