"""Regression checks for bounded exploration, recurrence and policy lifetime."""
from datetime import UTC, datetime, timedelta

import pytest

from adaptivedb.candidate_search.hint_searcher import HintSearcher
from adaptivedb.config import Settings
from adaptivedb.controller.models import PolicyStatus, PromotedPolicy
from adaptivedb.controller.promotion_controller import PromotionController, query_digest
from adaptivedb.opportunity.models import Opportunity
from adaptivedb.opportunity.net_benefit_estimator import NetBenefitEstimator


def opportunity():
    return Opportunity(opportunity_id="o", query_pattern_id="p", normalized_query="SELECT 1",
                       avg_latency_ms=1000, frequency_per_min=60)


@pytest.mark.asyncio
async def test_rotation_eventually_reaches_every_configuration():
    searcher = HintSearcher(Settings())
    seen = set()
    for _ in range(40):
        candidates = await searcher.search(opportunity())
        assert len(candidates) <= 8
        assert len({c.description.split(":")[0] for c in candidates}) == len(candidates)
        # Production confirms only the first three candidates when predictions tie.
        seen.update(c.description for c in candidates[:3])
    assert seen == {c.description for c in searcher._enumerate_hint_combinations(opportunity())}


def test_recurrence_can_cover_search_cost_but_predicted_slowdown_cannot():
    estimator = NetBenefitEstimator(Settings())
    beneficial = estimator.estimate(opportunity(), "c", -150, 0.4, 100)
    harmful = estimator.estimate(opportunity(), "c", 150, 0.4, 100)
    assert beneficial.expected_net_benefit > 0.05
    assert harmful.expected_net_benefit < 0


def test_expiry_and_manual_invalidation_remove_hints():
    controller = PromotionController(Settings())
    policy = PromotedPolicy(policy_id="policy", opportunity_id="o", candidate_id="c",
        query_pattern_id="p", hint_set_commands=["SET LOCAL enable_hashjoin = off"],
        shadow_speedup=0.2, estimated_net_benefit=0.1,
        expires_at=datetime.now(UTC) - timedelta(seconds=1))
    controller._active_policies["p"] = policy
    assert controller.get_hints_for_pattern("p") == []
    assert policy.status == PolicyStatus.EXPIRED
    policy.status = PolicyStatus.ACTIVE
    policy.expires_at = None
    controller.invalidate_all("statistics refreshed")
    assert controller.get_hints_for_pattern("p") == []


def test_policy_context_includes_bound_values():
    assert query_digest("SELECT %s", [1]) != query_digest("SELECT %s", [2])
