"""Bounded JOB pilot orchestration, with no live SQL or child processes."""
import json
from contextlib import nullcontext
from types import SimpleNamespace

import psycopg
import pytest

from experiments import job_native_pilot as pilot


class Connection:
    def __init__(self, timeout=False):
        self.commands = []
        self.timeout = timeout

    def transaction(self):
        return nullcontext()

    def execute(self, query):
        self.commands.append(query)
        if query.startswith("EXPLAIN"):
            return SimpleNamespace(fetchone=lambda: [[{"Plan": {"Node Type": "Result"}}]])
        if query.startswith("SELECT") and self.timeout:
            raise psycopg.errors.QueryCanceled("statement timeout")
        return SimpleNamespace(fetchall=lambda: [(7,)])


def test_native_measurement_readonly_limits_separate_timings_and_exact_hash():
    connection = Connection()
    result = pilot.measure_native(connection, "SELECT 7")
    assert result["status"] == "ok" and result["rows"] == 1
    assert len(result["result_hash"]) == 64
    assert result["plan_hash"] == "be8474db61286059"
    assert result["explain_ms"] >= 0 and result["query_ms"] >= 0
    assert connection.commands == [
        "SET TRANSACTION READ ONLY", "SET LOCAL statement_timeout = '30s'",
        "EXPLAIN (FORMAT JSON) SELECT 7", "SELECT 7",
    ]


def test_timeout_retained_as_failure_not_latency():
    result = pilot.measure_native(Connection(timeout=True), "SELECT 7")
    assert result["status"] == "statement_timeout"
    assert "query_ms" not in result and "result_hash" not in result


def test_pilot_refuses_app_database_before_asset_or_process_io(tmp_path):
    with pytest.raises(ValueError):
        pilot.run_native_pilot("dbname=adaptivedb", tmp_path, tmp_path / "out")


def test_existing_output_preserved(tmp_path):
    output = tmp_path / "out"
    output.mkdir()
    (output / "old.json").write_text("preserve")
    with pytest.raises(FileExistsError):
        pilot.run_native_pilot(
            "host=localhost port=5432 dbname=metaquery_job_primary_v1",
            tmp_path, output,
        )
    assert (output / "old.json").read_text() == "preserve"


def pilot_assets(tmp_path, monkeypatch):
    from benchmarks.job.official import QUERY_NAMES
    assets = tmp_path / "assets"
    (assets / "queries").mkdir(parents=True)
    for name in QUERY_NAMES:
        (assets / "queries" / name).write_text("SELECT 7")
    (assets / "manifest.json").write_text("{}")
    monkeypatch.setattr(pilot, "verify_assets", lambda _: {"status": "complete"})
    return assets


def test_checkpoints_timeout_and_continues_with_45_second_client_bound(tmp_path, monkeypatch):
    assets = pilot_assets(tmp_path, monkeypatch)
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        name = command[-1]
        status = "statement_timeout" if name == "1a.sql" else "ok"
        return SimpleNamespace(returncode=0, stdout=json.dumps({
            "query_id": name[:-4], "status": status,
        }))

    monkeypatch.setattr(pilot.subprocess, "run", run)
    output = tmp_path / "out"
    report = pilot.run_native_pilot(
        "host=localhost port=5432 dbname=metaquery_job_primary_v1", assets, output
    )
    assert report["status"] == "complete"
    assert len(report["queries"]) == 113
    assert report["queries"][0]["status"] == "statement_timeout"
    assert [c[0][-1] for c in calls[:2]] == ["1a.sql", "1b.sql"]
    assert all(c[1]["timeout"] == 45 for c in calls)
    assert json.loads((output / "results.json").read_text()) == report


def test_client_timeout_preserves_partial_and_stops(tmp_path, monkeypatch):
    assets = pilot_assets(tmp_path, monkeypatch)

    def run(command, **kwargs):
        raise pilot.subprocess.TimeoutExpired(command, 45)

    monkeypatch.setattr(pilot.subprocess, "run", run)
    output = tmp_path / "out"
    report = pilot.run_native_pilot(
        "host=localhost port=5432 dbname=metaquery_job_primary_v1", assets, output
    )
    assert report["status"] == "incomplete"
    assert report["queries"] == [{"query_id": "1a", "status": "client_deadline"}]
    assert (output / "results.json").is_file()


def test_missing_query_fails_before_worker_launch(tmp_path, monkeypatch):
    assets = pilot_assets(tmp_path, monkeypatch)
    (assets / "queries" / "33c.sql").unlink()
    monkeypatch.setattr(pilot.subprocess, "run", lambda *a, **kw: pytest.fail("child"))
    with pytest.raises(ValueError):
        pilot.run_native_pilot(
            "host=localhost port=5432 dbname=metaquery_job_primary_v1",
            assets, tmp_path / "out",
        )


@pytest.mark.parametrize("extra", ["hostaddr=192.0.2.44", "service=unapproved"])
def test_pilot_rejects_effective_route_overrides(extra):
    with pytest.raises(ValueError):
        pilot.validate_pilot_dsn(
            f"host=localhost port=5432 dbname=metaquery_job_primary_v1 {extra}"
        )


def test_pilot_rejects_environment_hostaddr(monkeypatch):
    monkeypatch.setenv("PGHOSTADDR", "192.0.2.44")
    with pytest.raises(ValueError):
        pilot.validate_pilot_dsn(
            "host=localhost port=5432 dbname=metaquery_job_primary_v1"
        )
