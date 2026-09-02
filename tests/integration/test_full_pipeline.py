"""
Integration test: full AdaptiveDB pipeline smoke test.

Requires: Docker services running (postgres + shadow).
Run with: pytest tests/integration/ -v
"""
from __future__ import annotations

import asyncio
import os
import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
def settings():
    from adaptivedb.config import get_settings
    return get_settings()


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.environ.get("CI") == "true",
    reason="Integration tests require running Docker services"
)
async def test_telemetry_collector_connects(settings):
    """Smoke test: telemetry collector should connect and return a snapshot."""
    from adaptivedb.telemetry.collector import TelemetryCollector
    collector = TelemetryCollector(settings)
    snapshot = await collector.collect()
    assert snapshot is not None
    assert snapshot.system_metrics is not None


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.environ.get("CI") == "true",
    reason="Integration tests require running Docker services"
)
async def test_shadow_executor_baseline(settings):
    """Shadow executor should run a simple query and return timing."""
    from adaptivedb.validator.shadow_executor import ShadowExecutor
    from adaptivedb.validator.models import ValidationStatus
    from adaptivedb.opportunity.models import Opportunity, OptimizationLayer
    from adaptivedb.candidate_search.models import Candidate, CandidateType, HintSet
    import uuid

    opp = Opportunity(
        opportunity_id=str(uuid.uuid4()),
        query_pattern_id="test_pattern",
        normalized_query="SELECT 1",
        target_layer=OptimizationLayer.QUERY_HINTS,
        avg_latency_ms=100.0,
        frequency_per_min=10.0,
    )
    candidate = Candidate(
        candidate_id=str(uuid.uuid4()),
        opportunity_id=opp.opportunity_id,
        candidate_type=CandidateType.HINT,
        hint_set=HintSet(),
    )
    executor = ShadowExecutor(settings)
    result = await executor.validate(opp, candidate)
    assert result.status == ValidationStatus.PASSED
    assert result.baseline_latency_ms >= 0
