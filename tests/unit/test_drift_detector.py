"""Unit tests for the drift detector."""
from __future__ import annotations

import pytest
from unittest.mock import MagicMock

from adaptivedb.detector.drift_detector import DriftDetector
from adaptivedb.detector.models import WorkloadRegime, WorkloadState


@pytest.fixture
def settings():
    from adaptivedb.config import get_settings
    return get_settings()


@pytest.fixture
def detector(settings):
    return DriftDetector(settings)


def _make_state(latency: float, regime: WorkloadRegime = WorkloadRegime.ANALYTICAL_SIMPLE) -> WorkloadState:
    return WorkloadState(regime=regime, avg_query_latency_ms=latency)


def test_no_drift_on_stable_workload(detector):
    """Stable latency window should not trigger drift."""
    for _ in range(20):
        signal = detector.update(_make_state(latency=300.0))
    assert not signal.is_drift_detected


def test_drift_detected_on_latency_spike(detector):
    """A sudden large latency spike should trigger drift."""
    for _ in range(15):
        detector.update(_make_state(latency=100.0))
    signal = None
    for _ in range(15):
        signal = detector.update(_make_state(latency=5000.0))
    assert signal is not None
    assert signal.is_drift_detected


def test_regime_change_triggers_drift(detector):
    """Changing workload regime should trigger a drift signal."""
    for _ in range(5):
        detector.update(_make_state(latency=200.0, regime=WorkloadRegime.OLTP_LIGHT))
    signal = detector.update(_make_state(latency=200.0, regime=WorkloadRegime.ANALYTICAL_COMPLEX))
    assert signal.is_drift_detected
    assert signal.previous_regime == WorkloadRegime.OLTP_LIGHT
    assert signal.new_regime == WorkloadRegime.ANALYTICAL_COMPLEX


def test_drift_severity_bounded(detector):
    """Drift severity must be in [0, 1]."""
    for _ in range(15):
        detector.update(_make_state(latency=100.0))
    for _ in range(15):
        signal = detector.update(_make_state(latency=99999.0))
    assert 0.0 <= signal.severity <= 1.0
