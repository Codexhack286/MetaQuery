"""
Shadow Executor — Runs a candidate plan on the shadow PostgreSQL container.

The shadow DB mirrors the primary's schema and data (or a recent snapshot).
All candidate evaluations happen here, keeping the main execution path clean.

Reference: PRD §6 — Shadow/Sandbox Validator.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import uuid
from contextlib import nullcontext
from typing import TYPE_CHECKING

import psycopg

from adaptivedb.validator.models import ValidationResult, ValidationStatus

if TYPE_CHECKING:
    from adaptivedb.candidate_search.models import Candidate
    from adaptivedb.config import Settings
    from adaptivedb.opportunity.models import Opportunity

logger = logging.getLogger(__name__)


class ShadowExecutor:
    """
    Executes query candidates on the shadow PostgreSQL instance.

    Measures:
      - baseline latency (native optimizer on shadow DB)
      - candidate latency (with hint set applied as SET commands)
      - validation overhead (time taken for the shadow execution process)
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def validate(self, opportunity: Opportunity, candidate: Candidate) -> ValidationResult:
        """Run baseline and candidate on shadow DB; return ValidationResult."""
        validation_id = str(uuid.uuid4())
        start_wall = time.perf_counter()

        result = ValidationResult(
            validation_id=validation_id,
            opportunity_id=opportunity.opportunity_id,
            candidate_id=candidate.candidate_id,
            status=ValidationStatus.RUNNING,
        )

        try:
            async with asyncio.timeout(self.settings.shadow.timeout_sec):
                async with await psycopg.AsyncConnection.connect(
                    self.settings.shadow_postgres.dsn, autocommit=False, connect_timeout=5
                ) as conn:
                    async with conn.transaction():
                        await conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                        baseline_ms, baseline_rows, baseline_hash, baseline_plan_hash = await self._run_query(
                            opportunity.normalized_query, [], conn, opportunity.parameters)
                        hint_cmds = candidate.hint_set.to_local_set_commands() if candidate.hint_set else []
                        shadow_ms, shadow_rows, shadow_hash, shadow_plan_hash = await self._run_query(
                            opportunity.normalized_query, hint_cmds, conn, opportunity.parameters)

            result.baseline_latency_ms = baseline_ms
            result.baseline_rows = baseline_rows
            result.baseline_result_hash = baseline_hash
            result.baseline_plan_hash = baseline_plan_hash
            result.shadow_latency_ms = shadow_ms
            result.shadow_rows = shadow_rows
            result.shadow_result_hash = shadow_hash
            result.shadow_plan_hash = shadow_plan_hash
            result.is_same_plan = bool(shadow_plan_hash and shadow_plan_hash == baseline_plan_hash)
            result.measured_speedup = (
                (baseline_ms - shadow_ms) / baseline_ms if baseline_ms > 0 else 0.0
            )
            result.status = ValidationStatus.PASSED
            logger.debug(
                "Shadow validation %s: baseline=%.1fms shadow=%.1fms speedup=%.3f same_plan=%s",
                validation_id[:8],
                baseline_ms,
                shadow_ms,
                result.measured_speedup,
                result.is_same_plan,
            )

        except TimeoutError:
            result.status = ValidationStatus.FAILED_TIMEOUT
            result.error_message = f"Shadow execution exceeded {self.settings.shadow.timeout_sec}s"
            logger.warning("Shadow validation timed out for %s", validation_id[:8])
        except Exception as exc:
            result.status = ValidationStatus.FAILED_ERROR
            result.error_message = str(exc)
            logger.exception("Shadow validation error for %s", validation_id[:8])

        result.validation_overhead_ms = (time.perf_counter() - start_wall) * 1000.0
        return result

    @staticmethod
    def _compute_plan_hash(root: dict) -> str:
        """Compute a structural signature hash of an EXPLAIN plan tree."""

        def plan_signature(node: dict) -> dict:
            sig = {
                k: node.get(k)
                for k in (
                    "Node Type",
                    "Join Type",
                    "Strategy",
                    "Index Name",
                    "Relation Name",
                    "Alias",
                    "Sort Key",
                    "Group Key",
                    "Parallel Aware",
                    "Workers Planned",
                    "Filter",
                    "Index Cond",
                    "Hash Cond",
                    "Subplan Name",
                )
                if node.get(k) is not None
            }
            sig["Plans"] = [plan_signature(child) for child in node.get("Plans", [])]
            return sig

        return hashlib.sha256(
            json.dumps(plan_signature(root), sort_keys=True).encode()
        ).hexdigest()[:16]

    async def _run_query(self, query: str, hint_cmds: list[str], connection=None,
                         parameters=None) -> tuple[float, int, str, str]:
        """
        Run a query on the shadow DB with optional SET commands.
        Returns (execution_time_ms, rows_returned, result_hash, plan_hash).
        """
        dsn = self.settings.shadow_postgres.dsn
        context = nullcontext(connection) if connection is not None else await psycopg.AsyncConnection.connect(
            dsn, autocommit=False, connect_timeout=5)
        async with context as conn:
            # PostgreSQL enforces read-only execution, including EXPLAIN ANALYZE.
            async with conn.transaction():
                if connection is None:
                    await conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                await conn.execute("SELECT set_config('statement_timeout', %s, true)",
                                   (str(int(self.settings.shadow.timeout_sec * 1000)),))
                for cmd in hint_cmds:
                    await conn.execute(cmd)

                # Use EXPLAIN ANALYZE to get execution time and plan structure
                explain_query = f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {query}"
                t0 = time.perf_counter()
                cur = await conn.execute(explain_query, parameters)
                row = await cur.fetchone()
                elapsed_ms = (time.perf_counter() - t0) * 1000.0

                if row:
                    plan = row[0]
                    if isinstance(plan, list) and plan:
                        root = plan[0].get("Plan", {})
                        exec_time = plan[0].get("Execution Time", elapsed_ms)
                        plan_hash = self._compute_plan_hash(root)
                        result_cursor = await conn.execute(query, parameters)
                        result_rows = await result_cursor.fetchall()
                        rows = len(result_rows)
                        result_hash = hashlib.sha256(
                            json.dumps(result_rows, default=str, separators=(",", ":")).encode()
                        ).hexdigest()
                        return float(exec_time), int(rows), result_hash, plan_hash

                return elapsed_ms, 0, "", ""
