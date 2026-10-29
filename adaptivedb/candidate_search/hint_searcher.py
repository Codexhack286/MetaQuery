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

    def __init__(self, settings: Settings) -> None:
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

        Uses the canonical candidate catalogue defined in
        adaptivedb.candidate_search.catalogue so search space is unified with the demo.
        """
        from adaptivedb.candidate_search.catalogue import CANDIDATE_TEMPLATES

        candidates = []
        for description, template in CANDIDATE_TEMPLATES:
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

