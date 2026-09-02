"""Candidate config (Phase 2) searcher — parallelism & execution configuration."""
from __future__ import annotations

import logging
import uuid
from typing import TYPE_CHECKING

from adaptivedb.candidate_search.models import Candidate, CandidateType

if TYPE_CHECKING:
    from adaptivedb.config import Settings
    from adaptivedb.opportunity.models import Opportunity

logger = logging.getLogger(__name__)

# PostgreSQL execution config parameters to explore (Phase 2)
_CONFIG_SPACE: list[dict] = [
    {"max_parallel_workers_per_gather": 2, "parallel_tuple_cost": 0.05},
    {"max_parallel_workers_per_gather": 4, "parallel_tuple_cost": 0.01},
    {"max_parallel_workers_per_gather": 0},  # disable parallelism
    {"work_mem": "256MB"},
    {"work_mem": "512MB"},
]


class ConfigSearcher:
    """
    Phase 2: Searches execution configuration space (parallelism, work_mem, etc.)

    Currently a stub — returns no candidates until Phase 2 is implemented.
    """

    def __init__(self, settings: "Settings") -> None:
        self.settings = settings

    async def search(self, opportunity: "Opportunity") -> list[Candidate]:
        """Search execution config space for this opportunity. Phase 2 TODO."""
        logger.debug("ConfigSearcher: Phase 2 not yet implemented — returning empty.")
        return []
