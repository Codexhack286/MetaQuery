"""
Correctness Checker — Verifies that a candidate produces the same results as the baseline.

Reference: PRD §6 — "A faster wrong query is not an optimization."
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from adaptivedb.validator.models import ValidationResult, ValidationStatus

if TYPE_CHECKING:
    from adaptivedb.config import Settings

logger = logging.getLogger(__name__)


class CorrectnessChecker:
    """
    Checks that shadow execution produces semantically equivalent results.

    Phase 1: Row count check (fast, catches plan-level cardinality mismatches).
    Phase 2 (TODO): Result hash comparison for full correctness guarantee.

    The PRD is explicit: correctness must never be bypassed.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def check(self, result: ValidationResult) -> bool:
        """
        Return True if the candidate result is considered correct.
        Sets result.is_correct and result.correctness_notes in place.
        """
        if result.status != ValidationStatus.PASSED:
            result.is_correct = False
            result.correctness_notes = f"Validation did not pass: {result.status.value}"
            return False

        # Phase 1: Row count parity check
        # Allow small tolerance for EXPLAIN ANALYZE row estimates
        baseline_rows = result.baseline_rows
        shadow_rows = result.shadow_rows

        if baseline_rows == 0 and shadow_rows == 0:
            if result.baseline_result_hash == result.shadow_result_hash:
                result.is_correct = True
                result.correctness_notes = "Both returned 0 rows with matching result hashes."
                return True
            result.is_correct = False
            result.correctness_notes = "Both returned 0 rows but result hashes differ."
            return False

        if baseline_rows == 0:
            result.is_correct = False
            result.correctness_notes = (
                f"Baseline returned 0 rows but shadow returned {shadow_rows}."
            )
            logger.warning("Correctness check FAILED: %s", result.correctness_notes)
            return False

        # Row count ratio check: within 1% tolerance
        ratio = abs(shadow_rows - baseline_rows) / max(baseline_rows, 1)
        if ratio > 0.01:
            result.is_correct = False
            result.correctness_notes = (
                f"Row count mismatch: baseline={baseline_rows}, shadow={shadow_rows} "
                f"(ratio={ratio:.4f} > 0.01)"
            )
            logger.warning("Correctness check FAILED: %s", result.correctness_notes)
            return False

        if result.baseline_result_hash != result.shadow_result_hash:
            result.is_correct = False
            result.correctness_notes = "Result hashes differ despite matching row counts."
            logger.warning("Correctness check FAILED: %s", result.correctness_notes)
            return False

        result.is_correct = True
        result.correctness_notes = (
            f"Row count and result hash checks passed "
            f"(baseline={baseline_rows}, shadow={shadow_rows})."
        )
        return True
