"""Unit tests for PostgreSQL candidate settings."""
from __future__ import annotations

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