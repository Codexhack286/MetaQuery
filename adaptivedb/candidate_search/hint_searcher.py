"""
Hint Searcher — Searches for candidate PostgreSQL optimizer hint sets.

Phase 1: enumerates a predefined space of optimizer hint combinations.
Phase 2 (TODO): use Bayesian optimization (Optuna) to guide the search.

Reference: PRD §4.4 Phase 1 — query-plan alternatives / optimizer hints.
"""
from __future__ import annotations

import logging
import uuid
from typing import TYPE_CHECKING

from adaptivedb.candidate_search.models import Candidate, CandidateType, HintSet
from adaptivedb.opportunity.models import Opportunity

if TYPE_CHECKING:
    from adaptivedb.config import Settings

logger = logging.getLogger(__name__)

# Maximum candidates to generate per opportunity (controls search breadth).
# Raised from 8 → 24 to cover all optimization dimensions.
_MAX_CANDIDATES = 24


class HintSearcher:
    """
    Generates candidate hint sets for a given opportunity.

    Produces a bounded set of `Candidate` objects for the orchestrator to evaluate.
    Candidates span all major PostgreSQL planner dimensions so the system can
    demonstrate improvement across join-heavy, aggregate-heavy, scan-bound,
    parallel-eligible, and memory-constrained query shapes — not just one.
    """

    def __init__(self, settings: "Settings") -> None:
        self.settings = settings

    async def search(self, opportunity: Opportunity) -> list[Candidate]:
        """
        Search for candidate optimizer hint sets for an opportunity.
        Returns at most _MAX_CANDIDATES candidates.
        """
        candidates = self._enumerate_hint_combinations(opportunity)
        logger.debug(
            "HintSearcher: generated %d candidates for pattern=%s",
            len(candidates),
            opportunity.query_pattern_id,
        )
        return candidates[:_MAX_CANDIDATES]

    def _enumerate_hint_combinations(self, opportunity: Opportunity) -> list[Candidate]:
        """
        Enumerate a diverse set of hint combinations across ALL major PostgreSQL
        optimization dimensions — not just join strategy.

        Organized in 8 groups so the optimizer can demonstrate improvement for
        join-heavy, aggregate-heavy, scan-bound, parallel-eligible, and
        memory-constrained query shapes:

          GROUP 1 — Join strategy     (hash / merge / nestloop)
          GROUP 2 — Scan strategy     (index / seq / bitmap / index-only)
          GROUP 3 — Aggregation       (hashagg vs sort-group)
          GROUP 4 — Memory            (work_mem at 64 / 256 / 512 MB)
          GROUP 5 — Parallelism       (4 / 8 workers / disabled)
          GROUP 6 — Cost calibration  (SSD / HDD / large-cache / low-cpu)
          GROUP 7 — Compound combos   (OLAP / analytics / OLTP / materialise)
          GROUP 8 — Baseline          (native, no hints)

        Phase 2: replace with Optuna TPE sampler for adaptive search.
        """
        hint_templates: list[tuple[str, dict]] = [
            # ── GROUP 1: Join strategy ─────────────────────────────────────
            # Hash join — great for large equi-joins where hash table fits in work_mem
            ("join:hash-only",
             {"enable_hashjoin": True, "enable_mergejoin": False, "enable_nestloop": False}),
            # Merge join — ideal when both sides are sorted / have matching indexes
            ("join:merge-only",
             {"enable_hashjoin": False, "enable_mergejoin": True, "enable_nestloop": False}),
            # Nested-loop — wins when inner side is tiny or highly selective
            ("join:nestloop-only",
             {"enable_hashjoin": False, "enable_mergejoin": False, "enable_nestloop": True}),

            # ── GROUP 2: Scan strategy ─────────────────────────────────────
            # Index scan — best for highly selective point-lookups
            ("scan:index-only",
             {"enable_seqscan": False, "enable_indexscan": True, "enable_bitmapscan": False}),
            # Sequential scan — better for low-selectivity full-table scans
            ("scan:seq-only",
             {"enable_seqscan": True, "enable_indexscan": False, "enable_bitmapscan": False}),
            # Bitmap scan — middle ground; batches index lookups, good for medium selectivity
            ("scan:bitmap-only",
             {"enable_seqscan": False, "enable_indexscan": False, "enable_bitmapscan": True}),
            # Index-only scan — zero heap fetches when a covering index exists
            ("scan:index-only-scan",
             {"enable_seqscan": False, "enable_indexonlyscan": True, "enable_bitmapscan": False}),

            # ── GROUP 3: Aggregation strategy ─────────────────────────────
            # Hash aggregate — avoids external sort; wins for high-cardinality GROUP BY
            ("agg:hash",
             {"enable_hashagg": True, "enable_sort": False}),
            # Sort + Group aggregate — less memory; wins when rows are pre-sorted
            ("agg:sort-group",
             {"enable_hashagg": False, "enable_sort": True}),

            # ── GROUP 4: Memory ────────────────────────────────────────────
            # Moderate work_mem — avoids disk spill on medium hash joins / sorts
            ("mem:work-mem-64MB",
             {"work_mem_kb": 65_536}),
            # Large work_mem — allows big hash tables; wins on large multi-join OLAP queries
            ("mem:work-mem-256MB",
             {"work_mem_kb": 262_144}),
            # Huge work_mem + force hash aggregate — in-memory aggregation
            ("mem:work-mem-512MB-hashagg",
             {"work_mem_kb": 524_288, "enable_hashagg": True, "enable_sort": False}),

            # ── GROUP 5: Parallelism ───────────────────────────────────────
            # 4 parallel workers — good for large seq-scan aggregations
            ("parallel:workers-4",
             {"max_parallel_workers_per_gather": 4, "parallel_tuple_cost": 0.1,
              "parallel_setup_cost": 100.0}),
            # 8 parallel workers — maximise throughput for OLAP queries
            ("parallel:workers-8",
             {"max_parallel_workers_per_gather": 8, "parallel_tuple_cost": 0.05,
              "parallel_setup_cost": 100.0}),
            # Disable parallelism — wins for small OLTP queries where overhead dominates
            ("parallel:disabled",
             {"max_parallel_workers_per_gather": 0}),

            # ── GROUP 6: Cost model calibration ───────────────────────────
            # SSD cost model — lower random_page_cost pushes planner toward index scans
            ("cost:ssd-random-page",
             {"random_page_cost": 1.1, "seq_page_cost": 1.0}),
            # HDD cost model — higher random_page_cost favors seq scans + hash joins
            ("cost:hdd-random-page",
             {"random_page_cost": 4.0, "seq_page_cost": 1.0}),
            # Larger effective_cache_size — tells planner more data fits in OS cache
            ("cost:large-cache",
             {"effective_cache_size_kb": 8_388_608}),  # 8 GB
            # Lower cpu_tuple_cost — reduces planner's estimate of filter overhead
            ("cost:low-cpu-tuple",
             {"cpu_tuple_cost": 0.005, "cpu_index_tuple_cost": 0.002}),

            # ── GROUP 7: Compound combos ───────────────────────────────────
            # SSD + high work_mem + hash join — well-tuned for OLAP on SSD
            ("compound:ssd-olap",
             {"random_page_cost": 1.1, "work_mem_kb": 131_072,
              "enable_hashjoin": True, "enable_nestloop": False}),
            # Parallel + large cache — maximises throughput for large analytical scans
            ("compound:parallel-analytics",
             {"max_parallel_workers_per_gather": 4, "effective_cache_size_kb": 4_194_304,
              "enable_hashagg": True}),
            # Index-scan + low random_page_cost — ideal for selective OLTP lookups
            ("compound:oltp-index",
             {"enable_seqscan": False, "enable_indexscan": True,
              "random_page_cost": 1.1, "max_parallel_workers_per_gather": 0}),
            # Enable materialisation — avoids re-scanning inner sides in nested loops
            ("compound:materialise",
             {"enable_material": True, "work_mem_kb": 65_536}),

            # ── GROUP 8: Baseline (no hints — native optimizer) ────────────
            ("baseline:native", {}),
        ]

        candidates = []
        for description, template in hint_templates:
            hint_set = HintSet(**template)
            candidates.append(
                Candidate(
                    candidate_id=str(uuid.uuid4()),
                    opportunity_id=opportunity.opportunity_id,
                    candidate_type=CandidateType.HINT,
                    hint_set=hint_set,
                    description=description,
                    search_iteration=len(candidates),
                )
            )
        return candidates
