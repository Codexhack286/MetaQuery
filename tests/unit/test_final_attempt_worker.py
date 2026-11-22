import json
import subprocess
import sys

from experiments.final_attempt import worker
from experiments.validation_budget.models import PairSample


class MemoryJournal:
    def __init__(self):
        self.events = []

    def append(self, event):
        self.events.append(event)


def test_persistent_worker_balances_and_uses_one_connection(monkeypatch):
    calls = []
    conn = object()

    def execute(actual, sql, hint, timeout_ms):
        calls.append((actual, hint, timeout_ms))
        return {"status": "ok", "rows": 1, "result_hash": "x", "wall_ms": 3}

    monkeypatch.setattr(worker, "execute_fresh", execute)
    log = MemoryJournal()
    result = worker.evaluate_session(conn, "join_range", "join:nestloop-only", 20, 52,
                                     (1, "x"), log)
    assert result["status"] == "complete"
    assert len(calls) == 40
    assert all(c[0] is conn and c[2] == 3000 for c in calls)
    assert [c[1] is None for c in calls[:4]] == [True, False, False, True]
    assert len([e for e in log.events if e["kind"] == "sample_end"]) == 40


def test_worker_stops_and_retains_wrong_result(monkeypatch):
    monkeypatch.setattr(worker, "execute_fresh",
                        lambda *a, **kw: {"status": "ok", "rows": 1,
                                          "result_hash": "wrong", "wall_ms": 1})
    log = MemoryJournal()
    result = worker.evaluate_session(object(), "join_broad", None, 20, 53, (1, "x"), log)
    assert result["status"] == "result_mismatch"
    assert len(result["samples"]) == 1
    assert log.events[-1]["kind"] == "sample_end"


def test_opportunity_uses_requested_horizon_and_fixed_statement_cap(monkeypatch):
    calls = []
    sample = PairSample(native_ms=100, candidate_ms=10, native_rows=1, candidate_rows=1,
                        native_hash="x", candidate_hash="x")

    def execute(conn, sql, hint, timeout_ms):
        calls.append(("execute", conn, timeout_ms))
        return {"status": "ok", "rows": 1, "result_hash": "x", "query_ms": 100}

    def plan(conn, sql, hint, timeout_ms):
        calls.append(("plan", conn, timeout_ms))
        return {"status": "ok", "plan_hash": "native" if hint is None else "candidate",
                "cost": 10}

    def pair(conn, sql, hint, first, timeout_ms):
        calls.append(("pair", conn, timeout_ms))
        return sample

    monkeypatch.setattr(worker, "execute_fresh", execute)
    monkeypatch.setattr(worker, "explain_sql", plan)
    monkeypatch.setattr(worker, "measure_pair", pair)
    log = MemoryJournal()
    result = worker.opportunity_session("p", "s", "join_range", 100, log)
    assert result["status"] == "accepted"
    assert all(c[2] <= 3000 for c in calls)
    assert len([c for c in calls if c[0] == "pair"]) == 3


def test_subprocess_rejects_unknown_query_before_opening_database(tmp_path):
    request = {"tag": "mqch_" + "a" * 24, "kind": "evaluation",
               "query_id": "SELECT 1", "horizon": 20, "seed": 52,
               "journal_path": str(tmp_path / "event.jsonl"), "selected": None,
               "expected": [1, "x"]}
    child = subprocess.run([sys.executable, "-m", "experiments.final_attempt.worker"],
                           input=json.dumps(request), capture_output=True, text=True, timeout=10)
    assert child.returncode != 0
    assert not (tmp_path / "event.jsonl").exists()


def test_smoke_evaluation_is_shortened_and_not_labelled_complete(monkeypatch):
    calls = []

    def execute(conn, sql, hint, timeout_ms):
        calls.append(timeout_ms)
        return {"status": "ok", "rows": 1, "result_hash": "x", "wall_ms": 1}

    monkeypatch.setattr(worker, "execute_fresh", execute)
    log = MemoryJournal()
    result = worker.evaluate_session(object(), "join_range", None, 20, 52,
                                     (1, "x"), log, pairs=2)
    assert result["status"] == "smoke_complete"
    assert len(result["samples"]) == 4
    assert len(calls) == 4
    assert [s["method"] for s in result["samples"]] == ["native", "policy", "policy", "native"]
