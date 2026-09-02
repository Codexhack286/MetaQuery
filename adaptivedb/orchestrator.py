"""
AdaptiveDB Orchestrator — Main async control loop.

Ties all intelligence planes together into the three-tier loop:
  Fast path  : native DBMS (not managed here)
  Warm loop  : telemetry aggregation + drift detection
  Deep loop  : opportunity gate → candidate search → shadow validate → promote/reject
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from adaptivedb.config import Settings

logger = logging.getLogger(__name__)


@dataclass
class OrchestratorState:
    """Mutable runtime state shared across loop iterations."""
    iteration: int = 0
    deep_iteration: int = 0
    total_opportunities_detected: int = 0
    total_promotions: int = 0
    total_rejections: int = 0
    total_rollbacks: int = 0
    is_running: bool = False


class Orchestrator:
    """
    Main async control loop for AdaptiveDB.

    Architecture:
      ┌─ warm_loop() ─────────────────────────────────────────┐
      │  Runs every `warm_interval_sec`                        │
      │  1. Collect telemetry                                   │
      │  2. Detect drift                                        │
      │  3. Flag workload regime change if needed               │
      └───────────────────────────────────────────────────────┘
      ┌─ deep_loop() ─────────────────────────────────────────┐
      │  Runs every `deep_interval_sec`                        │
      │  1. Run opportunity gate (rule-based or ML)             │
      │  2. For each opportunity:                               │
      │     a. Search for candidate improvements                │
      │     b. Estimate net benefit                             │
      │     c. Shadow-validate candidate                        │
      │     d. Promote or reject                               │
      └───────────────────────────────────────────────────────┘
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.state = OrchestratorState()
        self._stop_event = asyncio.Event()

        # Lazy imports to avoid circular deps at module level
        self._init_components()

    def _init_components(self) -> None:
        """Initialize all intelligence plane components."""
        from adaptivedb.candidate_search.hint_searcher import HintSearcher
        from adaptivedb.controller.promotion_controller import PromotionController
        from adaptivedb.controller.rollback_manager import RollbackManager
        from adaptivedb.cost_model.estimator import CostBenefitEstimator
        from adaptivedb.detector.drift_detector import DriftDetector
        from adaptivedb.detector.workload_classifier import WorkloadClassifier
        from adaptivedb.knowledge_base.store import KnowledgeBaseStore
        from adaptivedb.opportunity.gate import OpportunityGate
        from adaptivedb.telemetry.collector import TelemetryCollector
        from adaptivedb.validator.correctness_checker import CorrectnessChecker
        from adaptivedb.validator.shadow_executor import ShadowExecutor

        self.telemetry = TelemetryCollector(self.settings)
        self.drift_detector = DriftDetector(self.settings)
        self.workload_classifier = WorkloadClassifier(self.settings)
        self.opportunity_gate = OpportunityGate(self.settings)
        self.cost_estimator = CostBenefitEstimator(self.settings)
        self.hint_searcher = HintSearcher(self.settings)
        self.shadow_executor = ShadowExecutor(self.settings)
        self.correctness_checker = CorrectnessChecker(self.settings)
        self.promotion_controller = PromotionController(self.settings)
        self.rollback_manager = RollbackManager(self.settings)
        self.knowledge_base = KnowledgeBaseStore(self.settings)

        logger.info("All AdaptiveDB components initialized.")

    async def run(self) -> None:
        """Start both control loops concurrently."""
        self.state.is_running = True
        logger.info(
            "AdaptiveDB orchestrator starting. "
            "warm_interval=%.1fs  deep_interval=%.1fs",
            self.settings.controller.warm_interval_sec,
            self.settings.controller.deep_interval_sec,
        )
        async with asyncio.TaskGroup() as tg:
            tg.create_task(self._warm_loop(), name="warm_loop")
            tg.create_task(self._deep_loop(), name="deep_loop")

    async def stop(self) -> None:
        """Signal both loops to stop gracefully."""
        self._stop_event.set()

    # ── Warm Loop ─────────────────────────────────────────────────────────

    async def _warm_loop(self) -> None:
        """
        Runs on a short interval. Collects telemetry and checks for drift.
        Does NOT invoke the optimizer — this must stay cheap.
        """
        logger.info("Warm loop started (interval=%.1fs)", self.settings.controller.warm_interval_sec)
        while not self._stop_event.is_set():
            try:
                await self._warm_step()
            except Exception:
                logger.exception("Warm loop step failed — continuing.")
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self.settings.controller.warm_interval_sec,
                )
            except TimeoutError:
                pass  # Normal — just means the stop event didn't fire

    async def _warm_step(self) -> None:
        self.state.iteration += 1
        logger.debug("Warm step #%d", self.state.iteration)

        # 1. Collect telemetry snapshot
        telemetry_snapshot = await self.telemetry.collect()

        # 2. Classify workload
        workload_state = self.workload_classifier.classify(telemetry_snapshot)

        # 3. Check for drift
        drift_signal = self.drift_detector.update(workload_state)
        if drift_signal.is_drift_detected:
            logger.warning(
                "Workload drift detected! regime=%s  severity=%.3f",
                drift_signal.new_regime,
                drift_signal.severity,
            )
            # Invalidate cached policies in the knowledge base
            await self.knowledge_base.mark_stale(drift_signal)

        # Heuristic post-promotion safety check using observed pattern latency.
        for stats in telemetry_snapshot.pattern_stats:
            policy = next(
                (
                    active
                    for active in self.promotion_controller.active_policies
                    if active.query_pattern_id == stats.pattern_id
                ),
                None,
            )
            if policy is None:
                continue
            expected_latency = stats.avg_latency_ms * max(1.0 - policy.shadow_speedup, 0.01)
            rolled_back = await self.rollback_manager.check_and_rollback(
                self.promotion_controller,
                stats.pattern_id,
                stats.avg_latency_ms,
                expected_latency,
            )
            if rolled_back:
                self.state.total_rollbacks += 1

    # ── Deep Loop ─────────────────────────────────────────────────────────

    async def _deep_loop(self) -> None:
        """
        Runs on a longer interval. Core of AdaptiveDB's novelty:
        decide *whether* and *what* to optimize, then validate and promote.
        """
        logger.info("Deep loop started (interval=%.1fs)", self.settings.controller.deep_interval_sec)
        while not self._stop_event.is_set():
            try:
                await self._deep_step()
            except Exception:
                logger.exception("Deep loop step failed — continuing.")
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self.settings.controller.deep_interval_sec,
                )
            except TimeoutError:
                pass

    async def _deep_step(self) -> None:
        self.state.deep_iteration += 1
        logger.debug("Deep step #%d", self.state.deep_iteration)

        # 1. Collect fresh telemetry
        snapshot = await self.telemetry.collect()

        # 2. Opportunity gate: which queries/patterns are worth optimizing?
        opportunities = await self.opportunity_gate.evaluate(snapshot)
        if not opportunities:
            logger.debug("No optimization opportunities detected this cycle.")
            return

        self.state.total_opportunities_detected += len(opportunities)
        logger.info("Opportunity gate: %d opportunities detected.", len(opportunities))

        # 3. For each opportunity: search → estimate → validate → promote/reject
        for opp in opportunities:
            await self._process_opportunity(opp)

    async def _process_opportunity(self, opportunity) -> None:
        """
        Full optimization pipeline for a single opportunity:
          Candidate Search → Net Benefit Estimation → Shadow Validation → Promote / Reject
        """
        logger.info("Processing opportunity: query_pattern=%s", opportunity.query_pattern_id)

        # 4. Search for candidate plans / configs
        candidates = await self.hint_searcher.search(opportunity)
        if not candidates:
            logger.debug("No candidates found for %s", opportunity.query_pattern_id)
            return

        # 5. Estimate net benefit for each candidate
        ranked = []
        for candidate in candidates:
            benefit = await self.cost_estimator.estimate(opportunity, candidate)
            ranked.append((benefit, candidate))
        ranked.sort(key=lambda x: x[0].expected_net_benefit, reverse=True)

        best_benefit, best_candidate = ranked[0]
        if best_benefit.expected_net_benefit <= self.settings.gate.min_net_benefit_ratio:
            logger.info(
                "Best candidate net benefit %.4f below threshold %.4f — skipping.",
                best_benefit.expected_net_benefit,
                self.settings.gate.min_net_benefit_ratio,
            )
            self.state.total_rejections += 1
            return

        # 6. Shadow validate the best candidate
        validation_result = await self.shadow_executor.validate(opportunity, best_candidate)

        # 7. Correctness check
        is_correct = await self.correctness_checker.check(validation_result)
        if not is_correct:
            logger.warning("Candidate failed correctness check — rejecting.")
            self.state.total_rejections += 1
            return

        # 8. Promote or reject based on measured shadow benefit
        if validation_result.measured_speedup > self.settings.gate.min_net_benefit_ratio:
            await self.promotion_controller.promote(opportunity, best_candidate, validation_result)
            await self.knowledge_base.record_promotion(opportunity, best_candidate, validation_result)
            self.state.total_promotions += 1
            logger.info(
                "✓ Promoted candidate for %s (speedup=%.3f)",
                opportunity.query_pattern_id,
                validation_result.measured_speedup,
            )
        else:
            self.state.total_rejections += 1
            logger.info(
                "✗ Rejected candidate for %s (shadow speedup=%.3f below threshold)",
                opportunity.query_pattern_id,
                validation_result.measured_speedup,
            )
