"""
Hint Searcher — Searches for candidate PostgreSQL optimizer hint sets.

Phase 1: enumerates a predefined space of optimizer hint combinations.
Phase 2 (TODO): use Bayesian optimization (Optuna) to guide the search.

Reference: PRD §4.4 Phase 1 — query-plan alternatives / optimizer hints.
"""
from __future__ import annotations

import itertools
import logging
import uuid
from typing import TYPE_CHECKING

from adaptivedb.candidate_search.models import Candidate, CandidateType, HintSet
from adaptivedb.opportunity.models import Opportunity

if TYPE_CHECKING:
    from adaptivedb.config import Settings

logger = logging.getLogger(__name__)

# Predefined hint dimensions to explore in Phase 1
# Each entry is (hint_field_name, [values_to_try])
_HINT_DIMENSIONS: list[tuple[str, list]] = [
    ("enable_hashjoin", [True, False]),
    ("enable_nestloop", [True, False]),
    ("enable_mergejoin", [True, False]),
    ("enable_seqscan", [True, False]),
    ("enable_indexscan", [True, False]),
]

# Maximum candidates to generate per opportunity (controls search breadth)
_MAX_CANDIDATES = 8


class HintSearcher:
    """
    Generates candidate hint sets for a given opportunity.

    Produces a bounded set of `Candidate` objects for the orchestrator to evaluate.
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
        Enumerate a subset of hint combinations.
        Currently uses a small fixed set of promising combinations.
        Phase 2: use Optuna TPE sampler for smarter search.
        """
        # Curated hint templates (avoid full combinatorial explosion)
        hint_templates: list[dict] = [
            # Prefer hash join, disable nested loop (good for large joins)
            {"enable_hashjoin": True, "enable_nestloop": False, "enable_mergejoin": False},
            # Prefer merge join
            {"enable_hashjoin": False, "enable_nestloop": False, "enable_mergejoin": True},
            # Force index scan
            {"enable_seqscan": False, "enable_indexscan": True},
            # Force seq scan (for small tables)
            {"enable_seqscan": True, "enable_indexscan": False},
            # High work_mem (helps hash joins, sorts)
            {"work_mem_kb": 65536},
            # Very high work_mem
            {"work_mem_kb": 262144},
            # Lower random page cost (faster SSDs)
            {"random_page_cost": 1.1},
            # Default (no hints — baseline)
            {},
        ]

        candidates = []
        for i, template in enumerate(hint_templates):
            hint_set = HintSet(**template)
            candidates.append(
                Candidate(
                    candidate_id=str(uuid.uuid4()),
                    opportunity_id=opportunity.opportunity_id,
                    candidate_type=CandidateType.HINT,
                    hint_set=hint_set,
                    description=f"hint_template_{i}: {template}",
                    search_iteration=i,
                )
            )
        return candidates
