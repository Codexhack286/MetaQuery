"""Read-only v2 fixture semantics and strict ordered-hash validation."""
import json
from collections import Counter
from pathlib import Path

import psycopg
import pytest

from adaptivedb.candidate_search.models import HintSet
from adaptivedb.config import get_settings
from experiments.validation_budget.measurement import measure_pair

pytestmark = pytest.mark.integration
IDS = ("revenue_by_category", "top_products", "customer_spending", "sales_trend",
       "inventory_turnover", "review_avg")


def fixtures():
    from experiments.learned_admission.collect import default_protocol

    path = default_protocol("ordered-analytics-v2")["fixture_paths"][2]
    return {q["query_id"]: q["sql"] for q in json.loads(Path(path).read_text())}


@pytest.fixture
def conn():
    with psycopg.connect(get_settings().shadow_postgres.dsn, autocommit=True) as connection:
        with connection.transaction():
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            yield connection


@pytest.mark.parametrize("query_id", IDS)
def test_ordered_analytics_match_under_join_hints(query_id):
    # measure_pair creates its own read-only snapshot; do not nest its outer transaction.
    sql = fixtures()[query_id]
    with psycopg.connect(get_settings().shadow_postgres.dsn, autocommit=True) as conn:
        for candidate_first, hint in [
            (False, HintSet(enable_hashjoin=True, enable_mergejoin=False, enable_nestloop=False)),
            (True, HintSet(enable_hashjoin=False, enable_mergejoin=False, enable_nestloop=True)),
        ]:
            result = measure_pair(conn, sql, hint, candidate_first)
            assert result.correct, result.error
            assert result.native_hash == result.candidate_hash


@pytest.mark.parametrize("query_id", [q for q in IDS if q != "top_products"])
def test_ordering_preserves_complete_row_multiset(conn, query_id):
    sql = fixtures()[query_id]
    old = {q["query_id"]: q["sql"] for q in json.loads(
        Path("benchmarks/adaptiveshop/queries/analytics.json").read_text())}
    before = conn.execute(old[query_id]).fetchall()
    after = conn.execute(sql).fetchall()
    def serialize(rows):
        return Counter(json.dumps(r, default=str) for r in rows)
    assert serialize(before) == serialize(after)


def test_top_products_ties_have_deterministic_membership_and_order(conn):
    # Pure VALUES CTEs shadow table names: no fixture creation/mutation.
    products = ",".join(f"({i})" for i in range(12, 0, -1))
    items = ",".join(f"({i},{9 if i == 12 else 5})" for i in range(12, 0, -1))
    sql = (f"WITH products(product_id) AS (VALUES {products}), "
           f"order_items(product_id,quantity) AS (VALUES {items}) "
           + fixtures()["top_products"])
    expected_ids = [12, 1, 2, 3, 4, 5, 6, 7, 8, 9]
    for commands in ([], ["SET LOCAL enable_hashjoin = off"], ["SET LOCAL enable_nestloop = off"]):
        with conn.transaction(force_rollback=True):
            for command in commands:
                conn.execute(command)
            rows = conn.execute(sql).fetchall()
        assert [r[0] for r in rows] == expected_ids
