"""
Rollback Manager — Detects regressions and rolls back promoted policies.

Reference: PRD §6 — "Bad ML choice causes regressions" mitigation:
  uncertainty threshold, shadow evaluation, hard resource/SLA constraints, automatic rollback.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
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

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._rollback_history: list[RollbackEvent] = []
        self._regression_counts: dict[str, tuple[str, int]] = {}

    async def check_and_rollback(
        self,
        promotion_controller: PromotionController,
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
        policy = promotion_controller._active_policies.get(query_pattern_id)
        if not policy or policy.status != PolicyStatus.ACTIVE:
            self._regression_counts.pop(query_pattern_id, None)
            return False
        if regression_ratio <= _REGRESSION_THRESHOLD:
            self._regression_counts.pop(query_pattern_id, None)
            return False

        previous_id, previous_count = self._regression_counts.get(query_pattern_id, (policy.policy_id, 0))
        count = previous_count + 1 if previous_id == policy.policy_id else 1
        self._regression_counts[query_pattern_id] = (policy.policy_id, count)
        if count < self.settings.controller.rollback_consecutive_observations:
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
            policy.rolled_back_at = datetime.now(UTC)
            policy.rollback_reason = f"regression_ratio={regression_ratio:.3f}"
            del promotion_controller._active_policies[query_pattern_id]
            self._regression_counts.pop(query_pattern_id, None)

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
