"""
Rollback Manager — Detects regressions and rolls back promoted policies.

Reference: PRD §6 — "Bad ML choice causes regressions" mitigation:
  uncertainty threshold, shadow evaluation, hard resource/SLA constraints, automatic rollback.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from adaptivedb.controller.models import PolicyStatus, RollbackEvent

if TYPE_CHECKING:
    from adaptivedb.config import Settings
    from adaptivedb.controller.promotion_controller import PromotionController

logger = logging.getLogger(__name__)

# Regression threshold: observed latency more than 10% worse than expected → rollback
_REGRESSION_THRESHOLD = 0.10


class RollbackManager:
    """
    Monitors promoted policies for regressions and triggers rollback.

    Phase 1: latency regression threshold check.
    Phase 2: SLA constraint monitoring + uncertainty-gated rollback.
    """

    def __init__(self, settings: "Settings") -> None:
        self.settings = settings
        self._rollback_history: list[RollbackEvent] = []

    async def check_and_rollback(
        self,
        promotion_controller: "PromotionController",
        query_pattern_id: str,
        observed_latency_ms: float,
        expected_latency_ms: float,
    ) -> bool:
        """
        Check if observed latency has regressed beyond threshold.
        If so, roll back the active policy for this pattern.

        Returns True if a rollback was triggered.
        """
        if expected_latency_ms <= 0:
            return False

        regression_ratio = (observed_latency_ms - expected_latency_ms) / expected_latency_ms
        if regression_ratio <= _REGRESSION_THRESHOLD:
            return False

        logger.warning(
            "Regression detected for pattern=%s: observed=%.1fms expected=%.1fms (ratio=%.3f)",
            query_pattern_id,
            observed_latency_ms,
            expected_latency_ms,
            regression_ratio,
        )

        # Find and roll back the active policy
        policy = promotion_controller._active_policies.get(query_pattern_id)
        if policy and policy.status == PolicyStatus.ACTIVE:
            policy.status = PolicyStatus.ROLLED_BACK
            policy.rolled_back_at = datetime.now(timezone.utc)
            policy.rollback_reason = f"regression_ratio={regression_ratio:.3f}"
            del promotion_controller._active_policies[query_pattern_id]

            event = RollbackEvent(
                rollback_id=str(uuid.uuid4()),
                policy_id=policy.policy_id,
                trigger="regression_detected",
                observed_latency_ms=observed_latency_ms,
                expected_latency_ms=expected_latency_ms,
            )
            self._rollback_history.append(event)
            logger.info("Rolled back policy %s for pattern=%s", policy.policy_id[:8], query_pattern_id)
            return True

        return False

    @property
    def rollback_history(self) -> list[RollbackEvent]:
        return list(self._rollback_history)
