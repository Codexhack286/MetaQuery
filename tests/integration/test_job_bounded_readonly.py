"""Read-only JOB fixture diagnostics; no candidate search, seeding or data writes."""
import psycopg
import pytest

from benchmarks.job.official import REVISION
from experiments.job_bounded.contracts import EXPECTED
from experiments.job_bounded.worker import admit_sample, isolated_settings, rows_hash

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("role", ["primary", "shadow"])
def test_isolated_identity_and_readonly_rollback(tmp_path, role):
    settings = isolated_settings(tmp_path, "1a")
    database = settings.postgres if role == "primary" else settings.shadow_postgres
    with psycopg.connect(database.dsn, autocommit=True, connect_timeout=5) as conn:
        assert conn.execute(
            "SELECT manifest_sha256, revision FROM metaquery_job_control.fixture"
        ).fetchall() == [(EXPECTED["asset_manifest_sha256"], REVISION)]
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            with conn.transaction():
                conn.execute("SET TRANSACTION READ ONLY")
                conn.execute("CREATE TABLE job_bounded_forbidden_write(x int)")
        with pytest.raises(psycopg.errors.QueryCanceled):
            with conn.transaction():
                conn.execute("SET TRANSACTION READ ONLY")
                conn.execute("SET LOCAL statement_timeout='20ms'")
                conn.execute("SELECT pg_sleep(0.2)")
        assert conn.execute("SELECT 1").fetchone() == (1,)


def test_native_diagnostic_uses_production_hash_boundary(tmp_path):
    events = []
    sample = admit_sample(isolated_settings(tmp_path, "1a"), "SELECT 1",
                          "diagnostic/select1", events.append)
    assert sample["status"] == "ok"
    assert sample["rows"] == 1 and sample["result_hash"] == rows_hash([(1,)])
    assert sample["policy_id"] is None
    assert sample["wall_ms"] >= sample["query_ms"]
    assert [e["kind"] for e in events] == ["primary_start", "primary_end"]
