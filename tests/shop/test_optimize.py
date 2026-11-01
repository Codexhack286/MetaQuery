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


@pytest.fixture(scope="module")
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
def test_optimize_verdict_and_primary_untouched(seeded):
    before = _counts()
    with TestClient(create_app()) as client:
        assert client.get("/optimize").status_code == 200
        r = client.post("/optimize/run", data={"query_id": "revenue_by_category"})
    assert r.status_code == 200
    assert "Verdict" in r.text and (
        "DISPLAY CANDIDATE" in r.text or "REJECT" in r.text
    )
    assert _counts() == before


@pytest.mark.integration
def test_picker_lists_research_fixture(seeded):
    with TestClient(create_app()) as client:
        r = client.get("/optimize")
    assert r.status_code == 200
    assert "join_selective" in r.text
    assert "Research fixture" in r.text


@pytest.mark.integration
def test_research_selective_promotes_live(seeded):
    before = _counts()
    with TestClient(create_app()) as client:
        r = client.post("/optimize/run", data={"query_id": "join_selective"})
    assert r.status_code == 200
    assert "DISPLAY CANDIDATE" in r.text or "REJECT" in r.text
    assert _counts() == before


@pytest.mark.integration
def test_unknown_query_id_404(seeded):
    with TestClient(create_app()) as client:
        r = client.post("/optimize/run", data={"query_id": "no_such_query"})
    assert r.status_code == 404


def test_hint_sets_and_groups():
    from shop.routers.optimize import HINT_SETS

    assert len(HINT_SETS) == 26
    assert "baseline:native" in HINT_SETS
    assert "join:hash-only" in HINT_SETS
    assert "scan:index-only" in HINT_SETS

    assert "agg:hash" in HINT_SETS
    assert "mem:work-mem-256MB" in HINT_SETS
    assert "parallel:workers-4" in HINT_SETS
    assert "parallel:workers-2" in HINT_SETS
    assert "parallel:workers-8" in HINT_SETS
    assert "parallel:setup-cost-100" in HINT_SETS
    assert "parallel:workers-4-setup-100" in HINT_SETS
    assert "cost:ssd-random-page" in HINT_SETS
    assert "compound:ssd-olap" in HINT_SETS

    groups = {name.split(":")[0] for name in HINT_SETS if ":" in name}
    assert groups == {"join", "scan", "agg", "mem", "parallel", "cost", "compound", "baseline"}


@pytest.mark.integration
def test_picker_lists_scan_fixtures(seeded):
    with TestClient(create_app()) as client:
        r = client.get("/optimize")
    assert r.status_code == 200
    assert "scan_rare" in r.text
    assert "scan_common" in r.text
