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
import time
from dataclasses import dataclass
from statistics import median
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
        self.registered_queries: dict[str, str] = {}
        self.last_decision: dict = {}

        # Lazy imports to avoid circular deps at module level
        self._init_components()

    def register_query(self, query: str) -> str:
        """Allow a trusted, executable query to be selected by aggregate telemetry."""
        from adaptivedb.telemetry.collector import _normalize_query, _query_pattern_id
        pattern = _query_pattern_id(_normalize_query(query))
        self.registered_queries[pattern] = query
        return pattern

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
            self.promotion_controller.invalidate_all("workload drift")

        # Aggregate pg_stat_statements latency cannot be attributed to an active
        # policy. Rollback needs policy-attributed observations from a replay path.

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
            query = self.registered_queries.get(opp.query_pattern_id)
            if query is None:
                logger.debug("Skipping unregistered pattern %s", opp.query_pattern_id)
                continue
            opp = opp.model_copy(update={"normalized_query": query})
            await self._process_opportunity(opp)

    async def _process_opportunity(self, opportunity) -> None:
        """
        Full optimization pipeline for a single opportunity:
          Candidate Search → Net Benefit Estimation → Shadow Validation → Promote / Reject
        """
        logger.info("Processing opportunity: query_pattern=%s", opportunity.query_pattern_id)
        started = time.perf_counter()
        self.last_decision = {"pattern": opportunity.query_pattern_id, "outcome": "skipped", "validations": []}
        from adaptivedb.controller.promotion_controller import query_digest
        if self.promotion_controller.get_hints_for_pattern(opportunity.query_pattern_id):
            policy = self.promotion_controller._find_existing_policy(opportunity.query_pattern_id)
            if policy.query_digest == query_digest(opportunity.normalized_query, opportunity.parameters):
                return

        # 4. Search for candidate plans / configs
        candidates = await self.hint_searcher.search(opportunity)
        if not candidates:
            logger.debug("No candidates found for %s", opportunity.query_pattern_id)
            return

        # 5. Estimate net benefit for each candidate
        ranked = []
        for candidate in candidates:
            if candidate.description == "baseline:native":
                continue  # Every validation already measures native; never promote a no-op.
            benefit = await self.cost_estimator.estimate(opportunity, candidate)
            ranked.append((benefit, candidate))
        ranked.sort(key=lambda x: x[0].expected_net_benefit, reverse=True)
        validation_limit = max(1, self.settings.controller.max_validation_candidates)
        selected = ranked[:validation_limit]
        if not selected or selected[0][0].expected_net_benefit <= self.settings.gate.min_net_benefit_ratio:
            logger.info(
                "Best candidate net benefit %.4f below threshold %.4f — skipping.",
                selected[0][0].expected_net_benefit if selected else 0.0,
                self.settings.gate.min_net_benefit_ratio,
            )
            self.state.total_rejections += 1
            return

        # 6. Repeatedly validate a small, family-diverse candidate portfolio.
        validations = []
        validation_cost_ms = 0.0
        for _, candidate in selected:
            validation = await self._validate_repeated(opportunity, candidate)
            self.last_decision["validations"].append({"candidate": candidate.description,
                "result": validation.model_dump(mode="json")})
            validation_cost_ms += validation.validation_overhead_ms
            if validation.is_correct:
                validations.append((validation, candidate))
        if not validations:
            logger.warning("All screened candidates failed repeated correctness checks.")
            self.state.total_rejections += 1
            return

        validation_result, best_candidate = max(
            validations, key=lambda item: item[0].baseline_latency_ms - item[0].shadow_latency_ms
        )
        # Wall time includes search, ranking, failed validations, and correctness checks.
        validation_cost_ms = (time.perf_counter() - started) * 1000.0
        expected_repetitions = max(1, self.settings.controller.expected_repetitions)
        saving_per_rep = (
            validation_result.baseline_latency_ms - validation_result.shadow_latency_ms
        )
        net_benefit_ms = (
            saving_per_rep * expected_repetitions
            - validation_cost_ms
        )
        self.last_decision.update(search_cost_ms=validation_cost_ms, net_benefit_ms=net_benefit_ms,
                                  outcome="rejected")

        # 7. Promotion requires repeated correctness, measured effect, and net benefit.
        if (
            validation_result.measured_speedup > self.settings.gate.min_net_benefit_ratio
            and net_benefit_ms > 0
        ):
            opportunity = opportunity.model_copy(update={"expected_net_benefit":
                net_benefit_ms / max(validation_result.baseline_latency_ms * expected_repetitions, 1.0)})
            await self.promotion_controller.promote(opportunity, best_candidate, validation_result)
            await self.knowledge_base.record_promotion(opportunity, best_candidate, validation_result)
            self.state.total_promotions += 1
            self.last_decision["outcome"] = "promoted"
            logger.info(
                "✓ Promoted candidate for %s (speedup=%.3f net_benefit_ms=%.1f)",
                opportunity.query_pattern_id,
                validation_result.measured_speedup,
                net_benefit_ms,
            )
        else:
            self.state.total_rejections += 1
            logger.info(
                "✗ Rejected candidate for %s (shadow speedup=%.3f below threshold)",
                opportunity.query_pattern_id,
                validation_result.measured_speedup,
            )

    async def _validate_repeated(self, opportunity, candidate):
        """Validate one candidate repeatedly and aggregate by medians."""
        from adaptivedb.validator.models import ValidationStatus

        repetitions = max(1, self.settings.controller.validation_repetitions)
        results = []
        for _ in range(repetitions):
            result = await self.shadow_executor.validate(opportunity, candidate)
            await self.correctness_checker.check(result)
            results.append(result)

        first = results[0]
        baseline_hashes = {result.baseline_result_hash for result in results}
        baseline_rows = {result.baseline_rows for result in results}
        all_passed = all(
            result.status == ValidationStatus.PASSED and result.is_correct
            for result in results
        )
        same_baseline = len(baseline_hashes) == 1 and len(baseline_rows) == 1
        aggregate = results[-1].model_copy(
            update={
                "baseline_latency_ms": median(
                    result.baseline_latency_ms for result in results
                ),
                "shadow_latency_ms": median(
                    result.shadow_latency_ms for result in results
                ),
                "baseline_rows": first.baseline_rows,
                "baseline_result_hash": first.baseline_result_hash,
                "shadow_rows": first.shadow_rows,
                "shadow_result_hash": first.shadow_result_hash,
                "measured_speedup": 0.0,
                "is_correct": all_passed and same_baseline,
                "validation_overhead_ms": sum(
                    result.validation_overhead_ms for result in results
                ),
                "correctness_notes": (
                    "Repeated validation passed with stable native baseline."
                    if all_passed and same_baseline
                    else "Repeated validation failed correctness or native-baseline stability."
                ),
            }
        )
        if aggregate.baseline_latency_ms > 0:
            aggregate.measured_speedup = (
                aggregate.baseline_latency_ms - aggregate.shadow_latency_ms
            ) / aggregate.baseline_latency_ms
        return aggregate
