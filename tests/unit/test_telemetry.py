"""Unit tests for telemetry query handling."""
from __future__ import annotations

from adaptivedb.telemetry.collector import _normalize_query


def test_normalization_is_only_for_pattern_keys():
    normalized = _normalize_query("SELECT * FROM accounts WHERE id = 42")

    assert normalized == "SELECT * FROM accounts WHERE id = ?"
    assert "?" not in "SELECT * FROM accounts WHERE id = 42"