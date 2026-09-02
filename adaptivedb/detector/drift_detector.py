"""Drift Detector — detects workload regime changes using ADWIN-style statistics."""
from __future__ import annotations

import logging
from collections import deque
from typing import TYPE_CHECKING

from adaptivedb.detector.models import DriftSignal, WorkloadRegime, WorkloadState

if TYPE_CHECKING:
    from adaptivedb.config import Settings

logger = logging.getLogger(__name__)

_WINDOW_SIZE = 30      # history window for drift statistics
_DRIFT_THRESHOLD = 2.0  # z-score threshold for drift detection


class DriftDetector:
    """
    Statistical drift detector for workload latency and regime.

    Phase 1: simple z-score / mean-shift detector on a sliding window.
    Phase 2 (TODO): integrate river.drift.ADWIN for proper ADWIN algorithm.

    Reference: see PRD §4.1 — warm adaptation path should be cheap.
    """

    def __init__(self, settings: "Settings") -> None:
        self.settings = settings
        self._latency_window: deque[float] = deque(maxlen=_WINDOW_SIZE)
        self._regime_window: deque[WorkloadRegime] = deque(maxlen=_WINDOW_SIZE)
        self._last_regime: WorkloadRegime = WorkloadRegime.UNKNOWN

    def update(self, state: WorkloadState) -> DriftSignal:
        """Update the detector with a new workload state; return a drift signal."""
        self._latency_window.append(state.avg_query_latency_ms)
        self._regime_window.append(state.regime)

        # 1. Check regime change drift immediately
        regime_drift = self._check_regime_drift(state)
        self._last_regime = state.regime

        if regime_drift.is_drift_detected:
            return regime_drift

        # 2. Check latency drift if enough history is collected
        if len(self._latency_window) >= _WINDOW_SIZE // 2:
            return self._check_latency_drift(state)

        return DriftSignal(is_drift_detected=False)

    def _check_latency_drift(self, state: WorkloadState) -> DriftSignal:
        """Detect mean-shift in latency using a sliding window z-score."""
        import statistics

        window = list(self._latency_window)
        if len(window) < 4:
            return DriftSignal(is_drift_detected=False)

        half = len(window) // 2
        old_mean = statistics.mean(window[:half])
        new_mean = statistics.mean(window[half:])
        old_std = statistics.stdev(window[:half]) or 1.0

        z = abs((new_mean - old_mean) / old_std)
        if z > _DRIFT_THRESHOLD:
            severity = min(z / (_DRIFT_THRESHOLD * 3), 1.0)
            logger.debug("Latency drift z=%.2f (threshold=%.1f)", z, _DRIFT_THRESHOLD)
            return DriftSignal(
                is_drift_detected=True,
                previous_regime=self._last_regime,
                new_regime=state.regime,
                severity=severity,
                drifted_metrics=["avg_latency_ms"],
            )
        return DriftSignal(is_drift_detected=False)

    def _check_regime_drift(self, state: WorkloadState) -> DriftSignal:
        """Detect workload regime change."""
        if state.regime != self._last_regime and self._last_regime != WorkloadRegime.UNKNOWN:
            logger.info(
                "Regime change detected: %s → %s",
                self._last_regime.value,
                state.regime.value,
            )
            return DriftSignal(
                is_drift_detected=True,
                previous_regime=self._last_regime,
                new_regime=state.regime,
                severity=1.0,
                drifted_metrics=["workload_regime"],
            )
        return DriftSignal(is_drift_detected=False)
