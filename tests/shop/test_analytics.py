import json
import os
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from shop.app import create_app
from shop.seed import seed_db

DSN = os.getenv(
    "POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb"
)


@pytest.fixture(scope="module", autouse=True)
def seeded():
    seed_db(DSN)


@pytest.mark.integration
def test_all_six_queries_return_rows():
    queries = json.loads(Path("benchmarks/adaptiveshop/queries/analytics.json").read_text())
    assert len(queries) == 6
    with psycopg.connect(DSN) as conn:
        for q in queries:
            assert conn.execute(q["sql"]).fetchall(), q["query_id"]


@pytest.mark.integration
def test_analytics_page_sections():
    with TestClient(create_app()) as client:
        r = client.get("/analytics")
    assert r.status_code == 200
    for section in [
        "revenue_by_category",
        "top_products",
        "customer_spending",
        "sales_trend",
        "inventory_turnover",
        "review_avg",
    ]:
        assert section in r.text
