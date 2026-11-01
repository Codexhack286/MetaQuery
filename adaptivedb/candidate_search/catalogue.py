"""
Canonical catalogue of PostgreSQL optimizer hint candidates.

Single source of truth used by both the research HintSearcher and the
AdaptiveShop demonstration playground to prevent catalogue drift.
"""

from __future__ import annotations

from typing import Any

from adaptivedb.candidate_search.models import HintSet

# 26 templates across 8 distinct PostgreSQL planner dimensions
# (25 candidate techniques + 1 baseline native optimizer)
CANDIDATE_TEMPLATES: list[tuple[str, dict[str, Any]]] = [
    # ── GROUP 1: Join strategy ─────────────────────────────────────
    (
        "join:hash-only",
        {"enable_hashjoin": True, "enable_mergejoin": False, "enable_nestloop": False},
    ),
    (
        "join:merge-only",
        {"enable_hashjoin": False, "enable_mergejoin": True, "enable_nestloop": False},
    ),
    (
        "join:nestloop-only",
        {"enable_hashjoin": False, "enable_mergejoin": False, "enable_nestloop": True},
    ),
    # ── GROUP 2: Scan strategy ─────────────────────────────────────
    (
        "scan:index-only",
        {"enable_seqscan": False, "enable_indexscan": True, "enable_bitmapscan": False},
    ),
    (
        "scan:seq-only",
        {"enable_seqscan": True, "enable_indexscan": False, "enable_bitmapscan": False},
    ),
    (
        "scan:bitmap-only",
        {"enable_seqscan": False, "enable_indexscan": False, "enable_bitmapscan": True},
    ),
    (
        "scan:index-only-scan",
        {"enable_seqscan": False, "enable_indexonlyscan": True, "enable_bitmapscan": False},
    ),
    # ── GROUP 3: Aggregation strategy ──────────────────────────────
    ("agg:hash", {"enable_hashagg": True, "enable_sort": False}),
    ("agg:sort-group", {"enable_hashagg": False, "enable_sort": True}),
    # ── GROUP 4: Memory allocation ─────────────────────────────────
    ("mem:work-mem-64MB", {"work_mem_kb": 65_536}),
    ("mem:work-mem-256MB", {"work_mem_kb": 262_144}),
    (
        "mem:work-mem-512MB-hashagg",
        {"work_mem_kb": 524_288, "enable_hashagg": True, "enable_sort": False},
    ),
    # ── GROUP 5: Parallel worker scaling ───────────────────────────
    ("parallel:workers-2", {"max_parallel_workers_per_gather": 2}),
    ("parallel:workers-4", {"max_parallel_workers_per_gather": 4}),
    ("parallel:workers-8", {"max_parallel_workers_per_gather": 8}),
    ("parallel:setup-cost-100", {"parallel_setup_cost": 100.0}),
    (
        "parallel:workers-4-setup-100",
        {"max_parallel_workers_per_gather": 4, "parallel_setup_cost": 100.0},
    ),
    # ── GROUP 6: Cost model calibration ────────────────────────────
    ("cost:ssd-random-page", {"random_page_cost": 1.1, "seq_page_cost": 1.0}),
    ("cost:hdd-random-page", {"random_page_cost": 4.0, "seq_page_cost": 1.0}),
    ("cost:large-cache", {"effective_cache_size_kb": 8_388_608}),
    ("cost:low-cpu-tuple", {"cpu_tuple_cost": 0.005, "cpu_index_tuple_cost": 0.002}),
    # ── GROUP 7: Compound combinations ─────────────────────────────
    (
        "compound:ssd-olap",
        {
            "random_page_cost": 1.1,
            "work_mem_kb": 131_072,
            "enable_hashjoin": True,
            "enable_nestloop": False,
        },
    ),
    (
        "compound:parallel-analytics",
        {
            "max_parallel_workers_per_gather": 4,
            "effective_cache_size_kb": 4_194_304,
            "enable_hashagg": True,
        },
    ),
    (
        "compound:oltp-index",
        {
            "enable_seqscan": False,
            "enable_indexscan": True,
            "random_page_cost": 1.1,
            "max_parallel_workers_per_gather": 0,
        },
    ),
    ("compound:materialise", {"enable_material": True, "work_mem_kb": 65_536}),
    # ── GROUP 8: Baseline (native optimizer) ───────────────────────
    ("baseline:native", {}),
]

# Pre-instantiated HintSet map keyed by candidate name
HINT_SETS: dict[str, HintSet] = {
    name: HintSet(**template) for name, template in CANDIDATE_TEMPLATES
}

# Group lookup by candidate name
CANDIDATE_GROUPS: dict[str, str] = {
    name: name.split(":")[0] if ":" in name else "baseline" for name, _ in CANDIDATE_TEMPLATES
}
