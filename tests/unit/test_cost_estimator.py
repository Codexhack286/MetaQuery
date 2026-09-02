"""Unit tests for candidate benefit attribution."""
from __future__ import annotations

import pytest

from adaptivedb.candidate_search.models import Candidate
from adaptivedb.config import get_settings
from adaptivedb.cost_model.estimator import CostBenefitEstimator
from adaptivedb.opportunity.models import Opportunity


@pytest.mark.asyncio
async def test_estimate_preserves_candidate_id():
    opportunity = Opportunity(
        opportunity_id="opp-1",
        query_pattern_id="pattern-1",
        normalized_query="SELECT 1",
        avg_latency_ms=1000.0,
        frequency_per_min=10.0,
    )
    candidate = Candidate(candidate_id="candidate-1", opportunity_id="opp-1")

    estimate = await CostBenefitEstimator(get_settings()).estimate(opportunity, candidate)

    assert estimate.candidate_id == "candidate-1"