"""Live Plan D probes; no fixture loads or schema changes."""
import psycopg
import pytest

from adaptivedb.config import get_settings

pytestmark = pytest.mark.integration


@pytest.fixture
def conn():
    with psycopg.connect(get_settings().shadow_postgres.dsn, autocommit=True) as connection:
        yield connection


def test_paid_probe_is_stable_read_only_and_preserves_fixture(conn):
    from experiments.learned_admission.collect import probe_native

    before = conn.execute("SELECT count(*) FROM scan_orders").fetchone()[0]
    result = probe_native(conn, "SELECT count(*) FROM scan_orders")
    assert result["status"] == "complete"
    assert len(result["samples"]) == 3
    assert len({s["result_hash"] for s in result["samples"]}) == 1
    assert result["cost_ms"] > sum(s["query_ms"] for s in result["samples"])
    assert result["plan"]
    assert conn.execute("SELECT count(*) FROM scan_orders").fetchone()[0] == before


def test_probe_rejects_writes_and_retains_failure_cost(conn):
    from experiments.learned_admission.collect import probe_native

    checkpoints = []
    with pytest.raises(ValueError, match="read-only"):
        probe_native(conn, "DELETE FROM pg_catalog.pg_class WHERE false",
                     checkpoint=lambda p: checkpoints.append(dict(p)))
    assert checkpoints[-1]["status"] == "incomplete"
    assert checkpoints[-1]["cost_ms"] > 0
    assert conn.execute("SELECT 1").fetchone() == (1,)
