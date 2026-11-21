"""
Promotion Controller — Applies validated candidate changes to the primary DB.

Manages the active policy set and applies SET commands / pg_hint_plan hints
to the primary PostgreSQL instance.

Reference: PRD §4 — Step 7: Promotion / Rollback Controller.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import psycopg

from adaptivedb.controller.models import PolicyStatus, PromotedPolicy

if TYPE_CHECKING:
    from adaptivedb.candidate_search.models import Candidate
    from adaptivedb.config import Settings
    from adaptivedb.opportunity.models import Opportunity
    from adaptivedb.validator.models import ValidationResult

logger = logging.getLogger(__name__)


def query_digest(query: str, parameters=None) -> str:
    return hashlib.sha256(json.dumps([query, parameters], default=str).encode()).hexdigest()


class PromotionController:
    """
    Promotes validated candidates to the active policy set.

    Active policies are tracked in-memory (and persisted to the KB).
    Query settings are applied with SET LOCAL in a read-only transaction.
    Policies are scoped to exact executable SQL and bound parameters.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._active_policies: dict[str, PromotedPolicy] = {}
        self.observations: list[dict] = []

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
        if not validation_result.is_correct or validation_result.measured_speedup <= self.settings.gate.min_net_benefit_ratio:
            raise ValueError("Promotion requires verified correctness and measured improvement")
        hint_cmds = candidate.hint_set.to_local_set_commands() if candidate.hint_set else []

        policy = PromotedPolicy(
            policy_id=str(uuid.uuid4()),
            opportunity_id=opportunity.opportunity_id,
            candidate_id=candidate.candidate_id,
            query_pattern_id=opportunity.query_pattern_id,
            hint_set_commands=hint_cmds,
            shadow_speedup=validation_result.measured_speedup,
            expected_latency_ms=validation_result.shadow_latency_ms,
            query_digest=query_digest(opportunity.normalized_query, opportunity.parameters),
            expires_at=datetime.now(UTC) + timedelta(seconds=self.settings.controller.policy_ttl_sec),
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
        if policy and policy.expires_at and datetime.now(UTC) >= policy.expires_at:
            policy.status = PolicyStatus.EXPIRED
        if policy and policy.status == PolicyStatus.ACTIVE:
            return policy.hint_set_commands
        return []

    def invalidate_all(self, reason: str) -> None:
        """Expire policies after explicit schema/data/statistics changes or drift."""
        for policy in self._active_policies.values():
            policy.status = PolicyStatus.EXPIRED
            policy.rollback_reason = reason

    async def execute_query(self, query: str, query_pattern_id: str) -> tuple[float, int]:
        """Execute a query on primary PostgreSQL with its active policy applied."""
        rows, _, observation = await self.execute_rows(query, query_pattern_id)
        return observation["latency_ms"], len(rows)

    async def execute_rows(self, query: str, query_pattern_id: str, parameters=None):
        """Execute read-only SQL with local settings and policy-attributed latency.

        Only an exact SQL match may use a policy. Callers own the trusted query
        registry; this method never replays normalized pg_stat_statements text.
        """
        from adaptivedb.controller.rollback_manager import RollbackManager

        commands = self.get_hints_for_pattern(query_pattern_id)
        policy = self._active_policies.get(query_pattern_id)
        digest = query_digest(query, parameters)
        if policy and policy.query_digest != digest:
            commands = []
        applied_id = policy.policy_id if policy and commands else None
        async with await psycopg.AsyncConnection.connect(
            self.settings.postgres.dsn, autocommit=False,
            connect_timeout=5,
        ) as conn:
            async with conn.transaction():
                await conn.execute("SET TRANSACTION READ ONLY")
                await conn.execute("SELECT set_config('statement_timeout', %s, true)",
                                   (str(int(self.settings.shadow.timeout_sec * 1000)),))
                for command in commands:
                    await conn.execute(command)
                start = time.perf_counter()
                cursor = await conn.execute(query, parameters)
                rows = await cursor.fetchall()
                elapsed = (time.perf_counter() - start) * 1000.0
                columns = [column.name for column in cursor.description]
        observation = {"query_pattern_id": query_pattern_id, "policy_id": applied_id,
                       "latency_ms": elapsed, "rows": len(rows), "rolled_back": False}
        if applied_id:
            # Primary client timing includes transfer/fetch overhead; do not compare
            # it directly with PostgreSQL's shadow EXPLAIN execution time.
            if policy.runtime_reference_ms is None:
                policy.runtime_reference_ms = elapsed
            if not hasattr(self, "_rollback_manager"):
                self._rollback_manager = RollbackManager(self.settings)
            observation["rolled_back"] = await self._rollback_manager.check_and_rollback(
                self, query_pattern_id, elapsed, policy.runtime_reference_ms)
        self.observations.append(observation)
        del self.observations[:-1000]
        return rows, columns, observation
