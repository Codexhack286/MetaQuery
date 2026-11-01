"""Unit tests for PostgreSQL candidate settings."""

from __future__ import annotations

import pytest

from adaptivedb.candidate_search.models import HintSet


def test_load_fixture_has_seed():
    import inspect

    from benchmarks.join_crossover.setup import load_fixture

    sig = inspect.signature(load_fixture)
    assert "seed" in sig.parameters


def test_preset_default_none():
    from benchmarks.join_crossover.setup import create_parser

    args = create_parser().parse_args([])
    assert args.preset is None
    assert args.customers == 100_000
    assert args.orders == 2_000_000


def test_hint_set_uses_postgres_parameter_names():
    commands = HintSet(
        enable_hashjoin=False,
        work_mem_kb=65536,
        random_page_cost=1.1,
    ).to_set_commands()

    assert commands == [
        "SET enable_hashjoin = off;",
        "SET work_mem = '65536kB';",
        "SET random_page_cost = 1.1;",
    ]


def test_hint_set_can_be_transaction_local():
    assert HintSet(enable_hashjoin=True).to_local_set_commands() == [
        "SET LOCAL enable_hashjoin = on;",
    ]


def test_hint_set_expanded_knobs():
    commands = HintSet(
        enable_indexonlyscan=True,
        enable_material=False,
        max_parallel_workers_per_gather=4,
        parallel_setup_cost=50.0,
        cpu_tuple_cost=0.005,
        effective_cache_size_kb=8388608,
        enable_partitionwise_join=True,
        enable_partitionwise_aggregate=True,
    ).to_set_commands()

    assert "SET enable_indexonlyscan = on;" in commands
    assert "SET enable_material = off;" in commands
    assert "SET max_parallel_workers_per_gather = 4;" in commands
    assert "SET parallel_setup_cost = 50.0;" in commands
    assert "SET cpu_tuple_cost = 0.005;" in commands
    assert "SET effective_cache_size = '8388608kB';" in commands
    assert "SET enable_partitionwise_join = on;" in commands
    assert "SET enable_partitionwise_aggregate = on;" in commands


def test_hint_set_local_commands_all_knobs():
    local_cmds = HintSet(
        enable_indexonlyscan=True,
        enable_material=False,
        max_parallel_workers_per_gather=4,
        parallel_setup_cost=50.0,
        cpu_tuple_cost=0.005,
        effective_cache_size_kb=8388608,
        enable_partitionwise_join=True,
        enable_partitionwise_aggregate=True,
    ).to_local_set_commands()

    assert all(cmd.startswith("SET LOCAL ") for cmd in local_cmds)
    assert "SET LOCAL enable_indexonlyscan = on;" in local_cmds
    assert "SET LOCAL enable_material = off;" in local_cmds
    assert "SET LOCAL max_parallel_workers_per_gather = 4;" in local_cmds
    assert "SET LOCAL parallel_setup_cost = 50.0;" in local_cmds
    assert "SET LOCAL cpu_tuple_cost = 0.005;" in local_cmds
    assert "SET LOCAL effective_cache_size = '8388608kB';" in local_cmds
    assert "SET LOCAL enable_partitionwise_join = on;" in local_cmds
    assert "SET LOCAL enable_partitionwise_aggregate = on;" in local_cmds


def test_shared_catalogue_consistency():
    from adaptivedb.candidate_search.catalogue import (
        CANDIDATE_GROUPS as CAT_GROUPS,
    )
    from adaptivedb.candidate_search.catalogue import (
        CANDIDATE_TEMPLATES,
    )
    from adaptivedb.candidate_search.catalogue import (
        HINT_SETS as CAT_HINTS,
    )
    from shop.routers.optimize import CANDIDATE_GROUPS as SHOP_GROUPS
    from shop.routers.optimize import HINT_SETS as SHOP_HINTS

    # 25 candidates + 1 baseline native = 26 entries

    assert len(CANDIDATE_TEMPLATES) == 26
    assert len(CAT_HINTS) == 26
    assert len(CAT_GROUPS) == 26

    # Both modules share the exact same catalogue objects (no duplicate definitions)
    assert SHOP_HINTS is CAT_HINTS
    assert SHOP_GROUPS is CAT_GROUPS

    # Baseline is explicitly defined
    assert "baseline:native" in CAT_HINTS
    assert CAT_GROUPS["baseline:native"] == "baseline"


def test_hint_searcher_generates_24_diverse_candidates():
    from adaptivedb.candidate_search.hint_searcher import HintSearcher
    from adaptivedb.opportunity.models import Opportunity

    opp = Opportunity(
        opportunity_id="opp_test",
        query_pattern_id="pat_test",
        normalized_query="SELECT 1",
        avg_latency_ms=10.0,
        frequency_per_min=60.0,
    )
    searcher = HintSearcher(settings=None)  # type: ignore[arg-type]
    candidates = searcher._enumerate_hint_combinations(opp)

    assert len(candidates) == 26
    descriptions = [c.description for c in candidates]

    # Verify each optimization group is represented
    expected_prefixes = [
        "join:",
        "scan:",
        "agg:",
        "mem:",
        "parallel:",
        "cost:",
        "compound:",
        "baseline:native",
    ]
    for prefix in expected_prefixes:
        assert any(d.startswith(prefix) for d in descriptions), f"Missing prefix {prefix}"


async def test_hint_searcher_returns_family_diverse_portfolio():
    from adaptivedb.candidate_search.hint_searcher import HintSearcher
    from adaptivedb.config import get_settings
    from adaptivedb.opportunity.models import Opportunity

    opportunity = Opportunity(
        opportunity_id="opp_portfolio",
        query_pattern_id="pattern_portfolio",
        normalized_query="SELECT 1",
        avg_latency_ms=1000.0,
        frequency_per_min=60.0,
    )

    candidates = await HintSearcher(get_settings()).search(opportunity)
    families = [candidate.description.split(":", 1)[0] for candidate in candidates]

    assert len(candidates) == 8
    assert len(families) == len(set(families))
    assert {"join", "scan", "agg", "mem", "parallel", "cost", "compound", "baseline"} == set(
        families
    )


def test_plan_hash_distinguishes_structural_fields():
    from adaptivedb.validator.shadow_executor import ShadowExecutor

    base = {
        "Node Type": "Index Scan",
        "Relation Name": "orders",
        "Alias": "o",
        "Sort Key": ["o.created_at"],
        "Group Key": ["o.customer_id"],
        "Parallel Aware": False,
        "Plans": [],
    }

    assert ShadowExecutor._compute_plan_hash(base) == ShadowExecutor._compute_plan_hash(base)
    assert ShadowExecutor._compute_plan_hash(base) != ShadowExecutor._compute_plan_hash(
        {**base, "Relation Name": "payments"}
    )
    assert ShadowExecutor._compute_plan_hash(base) != ShadowExecutor._compute_plan_hash(
        {**base, "Sort Key": ["o.amount"]}
    )
    assert ShadowExecutor._compute_plan_hash(base) != ShadowExecutor._compute_plan_hash(
        {**base, "Group Key": ["o.order_id"]}
    )
    assert ShadowExecutor._compute_plan_hash(base) != ShadowExecutor._compute_plan_hash(
        {**base, "Workers Planned": 2}
    )


def test_native_reference_uses_median_and_mad():
    from shop.routers.optimize import _native_reference

    reference, mad_pct = _native_reference([10.0, 12.0, 11.0, 100.0])

    assert reference == 11.5
    assert mad_pct == pytest.approx(100.0 / 11.5)
