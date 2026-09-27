import os

import psycopg
import pytest
from fastapi.testclient import TestClient

from shop.app import create_app
from shop.seed import seed_db

DSN = os.getenv(
    "POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb"
)
SHADOW_DSN = os.getenv(
    "SHADOW_POSTGRES_DSN",
    "postgresql://adaptivedb:adaptivedb_secret@localhost:5433/adaptivedb_shadow",
)


@pytest.fixture(scope="module", autouse=True)
def seeded():
    seed_db(DSN)
    seed_db(SHADOW_DSN)
    from benchmarks.join_crossover.setup import load_fixture

    load_fixture(DSN, 100_000, 1_000_000, seed=42)
    load_fixture(SHADOW_DSN, 100_000, 1_000_000, seed=42)


def _counts():
    with psycopg.connect(DSN) as conn:
        return {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("orders", "order_items", "payments")
        }


@pytest.mark.integration
def test_optimize_verdict_and_primary_untouched():
    before = _counts()
    with TestClient(create_app()) as client:
        assert client.get("/optimize").status_code == 200
        r = client.post("/optimize/run", data={"query_id": "revenue_by_category"})
    assert r.status_code == 200
    assert "Verdict" in r.text and ("PROMOTE" in r.text or "REJECT" in r.text)
    assert _counts() == before


@pytest.mark.integration
def test_picker_lists_research_fixture():
    with TestClient(create_app()) as client:
        r = client.get("/optimize")
    assert r.status_code == 200
    assert "join_selective" in r.text
    assert "Research fixture" in r.text


@pytest.mark.integration
def test_research_selective_promotes_live():
    before = _counts()
    with TestClient(create_app()) as client:
        r = client.post("/optimize/run", data={"query_id": "join_selective"})
    assert r.status_code == 200
    assert "PROMOTE" in r.text
    assert _counts() == before


@pytest.mark.integration
def test_unknown_query_id_404():
    with TestClient(create_app()) as client:
        r = client.post("/optimize/run", data={"query_id": "no_such_query"})
    assert r.status_code == 404
