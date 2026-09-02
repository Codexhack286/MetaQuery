"""conftest.py — shared pytest fixtures."""
from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def set_test_env(tmp_path, monkeypatch):
    """Set environment variables for testing (no real DB needed for unit tests)."""
    monkeypatch.setenv("POSTGRES_HOST", "localhost")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    monkeypatch.setenv("POSTGRES_DB", "adaptivedb_test")
    monkeypatch.setenv("POSTGRES_USER", "adaptivedb")
    monkeypatch.setenv("POSTGRES_PASSWORD", "test")
    monkeypatch.setenv("SHADOW_POSTGRES_HOST", "localhost")
    monkeypatch.setenv("SHADOW_POSTGRES_PORT", "5433")
    monkeypatch.setenv("SHADOW_POSTGRES_DB", "adaptivedb_shadow_test")
    monkeypatch.setenv("SHADOW_POSTGRES_USER", "adaptivedb")
    monkeypatch.setenv("SHADOW_POSTGRES_PASSWORD", "test")
    monkeypatch.setenv("KNOWLEDGE_BASE_PATH", str(tmp_path / "test_kb.db"))
    monkeypatch.setenv("LOG_FILE", str(tmp_path / "test.log"))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", str(tmp_path / "mlruns"))
