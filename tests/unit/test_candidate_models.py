"""Unit tests for PostgreSQL candidate settings."""
from __future__ import annotations

from adaptivedb.candidate_search.models import HintSet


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