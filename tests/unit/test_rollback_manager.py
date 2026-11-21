"""Unit tests for heuristic post-promotion rollback."""
from __future__ import annotations

import pytest

from adaptivedb.config import get_settings
from adaptivedb.controller.models import PolicyStatus
from adaptivedb.controller.promotion_controller import PromotionController
from adaptivedb.controller.rollback_manager import RollbackManager


@pytest.fixture
def settings():
    return get_settings()


@pytest.mark.asyncio
async def test_regression_rolls_back_active_policy(settings):
    controller = PromotionController(settings)
    policy = controller._active_policies["pattern-1"] = type(
        "Policy",
        (),
        {
            "policy_id": "policy-1",
            "status": PolicyStatus.ACTIVE,
            "rolled_back_at": None,
            "rollback_reason": None,
        },
    )()

    manager = RollbackManager(settings)
    for _ in range(settings.controller.rollback_consecutive_observations - 1):
        assert not await manager.check_and_rollback(controller, "pattern-1", 130.0, 100.0)
    rolled_back = await manager.check_and_rollback(controller, "pattern-1", 130.0, 100.0)

    assert rolled_back is True
    assert policy.status == PolicyStatus.ROLLED_BACK
    assert "pattern-1" not in controller._active_policies
