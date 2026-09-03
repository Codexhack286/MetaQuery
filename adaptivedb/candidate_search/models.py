"""Candidate search data models."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class CandidateType(str, Enum):
    HINT = "hint"
    EXECUTION_CONFIG = "execution_config"
    INDEX_RECOMMENDATION = "index_recommendation"
    DATA_PLACEMENT = "data_placement"


class HintSet(BaseModel):
    """A set of PostgreSQL optimizer hints to apply."""
    enable_seqscan: bool | None = None
    enable_indexscan: bool | None = None
    enable_bitmapscan: bool | None = None
    enable_hashjoin: bool | None = None
    enable_mergejoin: bool | None = None
    enable_nestloop: bool | None = None
    enable_hashagg: bool | None = None
    enable_sort: bool | None = None
    work_mem_kb: int | None = None
    parallel_tuple_cost: float | None = None
    random_page_cost: float | None = None
    seq_page_cost: float | None = None

    def to_set_commands(self) -> list[str]:
        """Convert to SET commands for PostgreSQL."""
        parameter_names = {
            "work_mem_kb": "work_mem",
        }
        cmds = []
        for field_name, value in self.model_dump(exclude_none=True).items():
            pg_param = parameter_names.get(field_name, field_name)
            if isinstance(value, bool):
                cmds.append(f"SET {pg_param} = {'on' if value else 'off'};")
            elif field_name == "work_mem_kb":
                cmds.append(f"SET {pg_param} = '{value}kB';")
            else:
                cmds.append(f"SET {pg_param} = {value};")
        return cmds

    def to_local_set_commands(self) -> list[str]:
        """Convert settings to transaction-local PostgreSQL commands."""
        return [command.replace("SET ", "SET LOCAL ", 1) for command in self.to_set_commands()]


class Candidate(BaseModel):
    """A candidate optimization to evaluate."""
    candidate_id: str
    opportunity_id: str
    candidate_type: CandidateType = CandidateType.HINT
    hint_set: HintSet | None = None
    config_overrides: dict[str, Any] = Field(default_factory=dict)
    description: str = ""
    search_iteration: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
