"""Candidate search data models."""
from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class CandidateType(StrEnum):
    HINT = "hint"
    EXECUTION_CONFIG = "execution_config"
    INDEX_RECOMMENDATION = "index_recommendation"
    DATA_PLACEMENT = "data_placement"


class HintSet(BaseModel):
    """A set of PostgreSQL optimizer hints to apply.

    Covers all major planner knobs so the system can demonstrate improvement
    across every optimization dimension, not just join strategy:
      - Scan strategy   : seqscan / indexscan / bitmapscan / indexonlyscan
      - Join strategy   : hashjoin / mergejoin / nestloop
      - Aggregation     : hashagg (hash vs group aggregate)
      - Sort / Material : sort, material (avoid disk spills)
      - Parallelism     : max_parallel_workers_per_gather, parallel_tuple_cost,
                          parallel_setup_cost
      - Memory          : work_mem (hash joins, sorts, aggregates)
      - Cost model      : random_page_cost, seq_page_cost, cpu_tuple_cost,
                          cpu_index_tuple_cost, effective_cache_size_kb
      - Partitioning    : enable_partitionwise_join, enable_partitionwise_aggregate
    """
    # ── Scan strategy ──────────────────────────────────────────────────────
    enable_seqscan: bool | None = None
    enable_indexscan: bool | None = None
    enable_indexonlyscan: bool | None = None
    enable_bitmapscan: bool | None = None
    # ── Join strategy ──────────────────────────────────────────────────────
    enable_hashjoin: bool | None = None
    enable_mergejoin: bool | None = None
    enable_nestloop: bool | None = None
    # ── Aggregation ────────────────────────────────────────────────────────
    enable_hashagg: bool | None = None
    # ── Sort / Materialise ─────────────────────────────────────────────────
    enable_sort: bool | None = None
    enable_material: bool | None = None
    # ── Parallelism ────────────────────────────────────────────────────────
    max_parallel_workers_per_gather: int | None = None
    parallel_tuple_cost: float | None = None
    parallel_setup_cost: float | None = None
    # ── Memory ─────────────────────────────────────────────────────────────
    work_mem_kb: int | None = None
    # ── Cost model parameters ──────────────────────────────────────────────
    random_page_cost: float | None = None
    seq_page_cost: float | None = None
    cpu_tuple_cost: float | None = None
    cpu_index_tuple_cost: float | None = None
    effective_cache_size_kb: int | None = None
    # ── Partitioning ───────────────────────────────────────────────────────
    enable_partitionwise_join: bool | None = None
    enable_partitionwise_aggregate: bool | None = None

    def to_set_commands(self) -> list[str]:
        """Convert to SET commands for PostgreSQL."""
        parameter_names = {
            "work_mem_kb": "work_mem",
            "effective_cache_size_kb": "effective_cache_size",
        }
        cmds = []
        for field_name, value in self.model_dump(exclude_none=True).items():
            pg_param = parameter_names.get(field_name, field_name)
            if isinstance(value, bool):
                cmds.append(f"SET {pg_param} = {'on' if value else 'off'};")
            elif field_name == "work_mem_kb":
                cmds.append(f"SET {pg_param} = '{value}kB';")
            elif field_name == "effective_cache_size_kb":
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
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

