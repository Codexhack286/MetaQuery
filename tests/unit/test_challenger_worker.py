import io
import json
import subprocess
import sys

from experiments.challenger import worker
from experiments.validation_budget.models import PairSample


def test_worker_admission_uses_only_builtin_query(monkeypatch):
    seen = []
    monkeypatch.setattr(worker, "execute_fresh", lambda conn, sql, hint, timeout_ms:
                        seen.append((sql, hint, timeout_ms)) or {"status": "ok"})
    result = worker.execute_operation(object(), "join_selective", "admission", None, 1000, False)
    assert result["status"] == "ok"
    assert seen == [(worker.FIXTURES["join_selective"], None, 1000)]


def test_worker_pair_is_serialized_and_bounded(monkeypatch):
    sample = PairSample(native_ms=10, candidate_ms=5, native_rows=1, candidate_rows=1,
                        native_hash="x", candidate_hash="x")
    monkeypatch.setattr(worker, "measure_pair",
                        lambda conn, sql, hint, candidate_first, timeout_ms: sample)
    result = worker.execute_operation(object(), "join_selective", "pair",
                                      "join:nestloop-only", 1000, True)
    assert result["status"] == "ok"
    assert result["sample"]["correct"] is True


def test_worker_refuses_unknown_inputs_without_db_access():
    for query, kind, name in (("not-a-query", "admission", None),
                              ("join_broad", "pair", "bad"),
                              ("join_broad", "drop", None)):
        result = worker.execute_operation(object(), query, kind, name, 1000, False)
        assert result["status"] == "invalid_request"


def test_worker_entry_rejects_untrusted_session_before_connecting():
    request = {"query_id": "join_selective", "kind": "admission", "name": None,
               "timeout_ms": 1000, "candidate_first": False, "role": "shadow",
               "tag": "untrusted"}
    result = subprocess.run([sys.executable, "-m", "experiments.challenger.worker"],
                            input=json.dumps(request), text=True, capture_output=True, timeout=10)
    assert result.returncode != 0
    assert json.loads(result.stdout)["status"] == "invalid_request"


def test_opportunity_reuses_connections_and_balances_pairs(monkeypatch):
    calls = []
    sample = PairSample(native_ms=1000, candidate_ms=100, native_rows=1,
                        candidate_rows=1, native_hash="x", candidate_hash="x")

    def fake(conn, query_id, kind, name, timeout_ms, candidate_first):
        calls.append((conn, kind, name, candidate_first))
        if kind == "admission":
            return {"status": "ok", "query_ms": 1000, "rows": 1, "result_hash": "x"}
        if kind == "plan":
            return {"status": "ok", "plan_hash": "native" if name is None else "candidate",
                    "cost": 10}
        return {"status": "ok", "sample": sample.to_dict()}

    monkeypatch.setattr(worker, "execute_operation", fake)
    result = worker.execute_opportunity("primary", "shadow", "join_selective", 20, 10000)
    assert result["status"] == "accepted"
    assert calls[0][:2] == ("primary", "admission")
    assert all(c[0] == "shadow" for c in calls[1:])
    assert [c[3] for c in calls if c[1] == "pair"] == [False, True, False]


def test_opportunity_forwards_durable_event_callback(monkeypatch):
    observed = []

    def fake_optimize(run, candidates, horizon, cap_ms, observe=None):
        observe({"phase": "start", "kind": "admission", "name": None})
        return {"status": "incomplete"}

    monkeypatch.setattr(worker, "optimize", fake_optimize)
    worker.execute_opportunity("p", "s", "join_broad", 20, 1000, observe=observed.append)
    assert observed == [{"phase": "start", "kind": "admission", "name": None}]


def test_worker_persists_opportunity_events_and_result(tmp_path, monkeypatch, capsys):
    from contextlib import nullcontext

    from experiments.challenger.journal import read_journal

    path = tmp_path / "events.jsonl"
    request = {"query_id": "join_selective", "kind": "opportunity", "role": "shadow",
               "tag": "mqch_" + "a" * 24, "horizon": 20, "cap_ms": 1000,
               "journal_path": str(path)}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(request)))
    monkeypatch.setattr(worker.psycopg, "connect", lambda *a, **kw: nullcontext(object()))

    def fake(primary, shadow, query, horizon, cap, observe=None):
        observe({"phase": "start", "kind": "admission", "name": None})
        return {"status": "rejected"}

    monkeypatch.setattr(worker, "execute_opportunity", fake)
    assert worker.main() == 0
    records = read_journal(path)
    assert records[0]["event"]["kind"] == "opportunity_start"
    assert records[1]["event"]["phase"] == "start"
    assert records[-1]["event"]["result"]["status"] == "rejected"
    assert json.loads(capsys.readouterr().out)["status"] == "rejected"
