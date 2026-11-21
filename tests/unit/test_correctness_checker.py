"""Unit tests for shadow result equivalence checks."""
from __future__ import annotations

import pytest

from adaptivedb.validator.correctness_checker import CorrectnessChecker
from adaptivedb.validator.models import ValidationResult, ValidationStatus


def _result(**overrides):
    values = {
        "validation_id": "validation-1",
        "opportunity_id": "opportunity-1",
        "candidate_id": "candidate-1",
        "status": ValidationStatus.PASSED,
        "baseline_rows": 2,
        "shadow_rows": 2,
        "baseline_result_hash": "same",
        "shadow_result_hash": "same",
    }
    values.update(overrides)
    return ValidationResult(**values)


@pytest.mark.asyncio
async def test_matching_rows_and_hashes_are_correct():
    result = _result()

    assert await CorrectnessChecker(None).check(result) is True


@pytest.mark.asyncio
async def test_matching_row_counts_with_different_hashes_fail():
    result = _result(shadow_result_hash="different")

    assert await CorrectnessChecker(None).check(result) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("rows,baseline_hash,shadow_hash", [
    (100, "", ""),
    (0, "", ""),
    (101, "same", "same"),
])
async def test_missing_hash_or_row_count_mismatch_fails(rows, baseline_hash, shadow_hash):
    result = _result(baseline_rows=100 if rows == 101 else rows, shadow_rows=rows,
                     baseline_result_hash=baseline_hash, shadow_result_hash=shadow_hash)
    assert await CorrectnessChecker(None).check(result) is False
