"""Non-destructive read-only measurement checks against existing shadow DB."""
import psycopg
import pytest

from adaptivedb.candidate_search.models import HintSet
from adaptivedb.config import get_settings

pytestmark = pytest.mark.integration


@pytest.fixture
def conn():
    with psycopg.connect(get_settings().shadow_postgres.dsn, autocommit=True) as connection:
        yield connection


@pytest.mark.parametrize("candidate_first", [False, True])
def test_pair_savepoints_reset_hints_and_detect_mismatch(conn, candidate_first):
    from experiments.validation_budget.measurement import measure_pair

    original = conn.execute("SHOW enable_hashjoin").fetchone()[0]
    toggle = original != "on"
    result = measure_pair(conn, "SELECT current_setting('enable_hashjoin')",
                          HintSet(enable_hashjoin=toggle), candidate_first)
    assert not result.correct
    assert result.native_hash != result.candidate_hash
    assert result.native_rows == result.candidate_rows == 1
    assert result.pair_wall_ms > 0
    assert conn.execute("SHOW enable_hashjoin").fetchone()[0] == original


def test_pair_rejects_writes_preserves_cost_and_connection(conn):
    from experiments.validation_budget.measurement import measure_pair

    result = measure_pair(conn, "DELETE FROM pg_catalog.pg_class WHERE false", HintSet(), False)
    assert result.status == "error"
    assert not result.correct
    assert "read-only" in result.error
    assert result.pair_wall_ms > 0
    assert conn.execute("SELECT 1").fetchone() == (1,)


def test_pair_timeout_is_failure_not_free_success(conn):
    from experiments.validation_budget.measurement import measure_pair

    result = measure_pair(conn, "SELECT pg_sleep(0.1)", HintSet(), False, timeout_ms=5)
    assert result.status == "timeout"
    assert not result.correct
    assert result.pair_wall_ms >= 5
    assert conn.execute("SELECT 1").fetchone() == (1,)


def test_fresh_execution_includes_settings_and_resets_them(conn):
    from experiments.validation_budget.measurement import execute_fresh

    original = conn.execute("SHOW work_mem").fetchone()[0]
    result = execute_fresh(conn, "SELECT 1", HintSet(work_mem_kb=65536))
    assert result["status"] == "ok"
    assert result["rows"] == 1
    assert result["result_hash"]
    assert result["wall_ms"] > 0
    assert conn.execute("SHOW work_mem").fetchone()[0] == original


def test_second_arm_error_preserves_completed_first_arm(conn):
    from experiments.validation_budget.measurement import measure_pair

    # Candidate arm errors, native arm succeeds. No data/schema mutation.
    result = measure_pair(conn,
        "SELECT CASE WHEN current_setting('enable_hashjoin') = 'off' "
        "THEN 1 / (random() * 0)::integer ELSE 1 END",
        HintSet(enable_hashjoin=False), False)
    assert result.status == "error"
    assert result.native_ms > 0
    assert result.native_rows == 1
    assert result.native_hash
    assert not result.candidate_hash
    assert result.failed_arm == "candidate"
