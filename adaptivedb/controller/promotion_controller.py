"""
Promotion Controller — Applies validated candidate changes to the primary DB.

Manages the active policy set and applies SET commands / pg_hint_plan hints
to the primary PostgreSQL instance.

Reference: PRD §4 — Step 7: Promotion / Rollback Controller.
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import TYPE_CHECKING

import psycopg

from adaptivedb.controller.models import PolicyStatus, PromotedPolicy

if TYPE_CHECKING:
    from adaptivedb.candidate_search.models import Candidate
    from adaptivedb.config import Settings
    from adaptivedb.opportunity.models import Opportunity
    from adaptivedb.validator.models import ValidationResult

logger = logging.getLogger(__name__)


class PromotionController:
    """
    Promotes validated candidates to the active policy set.

    Active policies are tracked in-memory (and persisted to the KB).
    For each active policy, the hint SET commands are applied at session start
    via PostgreSQL ALTER ROLE ... SET or pg_hint_plan (Phase 2).
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._active_policies: dict[str, PromotedPolicy] = {}

    @property
    def active_policies(self) -> list[PromotedPolicy]:
        return list(self._active_policies.values())

    async def promote(
        self,
        opportunity: Opportunity,
        candidate: Candidate,
        validation_result: ValidationResult,
    ) -> PromotedPolicy:
        """Promote a validated candidate to the active policy set."""
        hint_cmds = candidate.hint_set.to_set_commands() if candidate.hint_set else []

        policy = PromotedPolicy(
            policy_id=str(uuid.uuid4()),
            opportunity_id=opportunity.opportunity_id,
            candidate_id=candidate.candidate_id,
            query_pattern_id=opportunity.query_pattern_id,
            hint_set_commands=hint_cmds,
            shadow_speedup=validation_result.measured_speedup,
            estimated_net_benefit=opportunity.expected_net_benefit,
            status=PolicyStatus.ACTIVE,
        )

        # Supersede any existing policy for this pattern
        existing = self._find_existing_policy(opportunity.query_pattern_id)
        if existing:
            existing.status = PolicyStatus.SUPERSEDED
            logger.info("Superseding policy %s for pattern %s", existing.policy_id[:8], opportunity.query_pattern_id)

        self._active_policies[opportunity.query_pattern_id] = policy
        logger.info(
            "Promoted policy %s for pattern=%s (speedup=%.3f, %d hint commands)",
            policy.policy_id[:8],
            opportunity.query_pattern_id,
            policy.shadow_speedup,
            len(hint_cmds),
        )
        return policy

    def _find_existing_policy(self, query_pattern_id: str) -> PromotedPolicy | None:
        return self._active_policies.get(query_pattern_id)

    def get_hints_for_pattern(self, query_pattern_id: str) -> list[str]:
        """Return active hint SET commands for a query pattern (fast path lookup)."""
        policy = self._active_policies.get(query_pattern_id)
        if policy and policy.status == PolicyStatus.ACTIVE:
            return policy.hint_set_commands
        return []

    async def execute_query(self, query: str, query_pattern_id: str) -> tuple[float, int]:
        """Execute a query on primary PostgreSQL with its active policy applied."""
        start = time.perf_counter()
        async with await psycopg.AsyncConnection.connect(
            self.settings.postgres.dsn, autocommit=True
        ) as conn:
            for command in self.get_hints_for_pattern(query_pattern_id):
                await conn.execute(command)
            cursor = await conn.execute(query)
            rows = await cursor.fetchall()
        return (time.perf_counter() - start) * 1000.0, len(rows)
