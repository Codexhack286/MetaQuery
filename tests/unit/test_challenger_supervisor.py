import json

from experiments.challenger import supervisor
from experiments.challenger.journal import Journal


def test_supervisor_fails_closed_if_cleanup_unverified(monkeypatch):
    monkeypatch.setattr(supervisor, "run_process", lambda *a, **k: {
        "status": "ok", "stdout": json.dumps({"status": "ok", "query_ms": 10}),
        "stderr": "", "returncode": 0, "wall_ms": 2,
    })
    monkeypatch.setattr(supervisor, "session_quiescent", lambda *a: False)
    result = supervisor.run_operation("join_selective", "shadow", "admission",
                                      None, 1000, False, "mqch_" + "a" * 24)
    assert result["status"] == "cleanup_unverified"


def test_supervisor_keeps_client_timeout(monkeypatch):
    monkeypatch.setattr(supervisor, "run_process", lambda *a, **k: {
        "status": "timeout", "stdout": "", "stderr": "", "returncode": None, "wall_ms": 100,
    })
    monkeypatch.setattr(supervisor, "session_quiescent", lambda *a: True)
    result = supervisor.run_operation("join_broad", "shadow", "plan",
                                      None, 1000, False, "mqch_" + "b" * 24)
    assert result["status"] == "timeout"
    assert result["worker_wall_ms"] == 100


def test_supervisor_reconstructs_pair(monkeypatch):
    sample = {"native_ms": 10, "candidate_ms": 5, "native_rows": 1,
              "candidate_rows": 1, "native_hash": "x", "candidate_hash": "x",
              "correct": True}
    monkeypatch.setattr(supervisor, "run_process", lambda *a, **k: {
        "status": "ok", "stdout": json.dumps({"status": "ok", "sample": sample}),
        "stderr": "", "returncode": 0, "wall_ms": 2,
    })
    monkeypatch.setattr(supervisor, "session_quiescent", lambda *a: True)
    result = supervisor.run_operation("join_selective", "shadow", "pair",
                                      "join:nestloop-only", 1000, False, "mqch_" + "c" * 24)
    assert result["status"] == "ok"
    assert result["sample"].correct


def test_opportunity_cannot_accept_if_full_wall_cost_consumes_savings(monkeypatch):
    payload = {"status": "accepted", "selected": "join:nestloop-only",
               "decision": {"accepted": True, "saving_ms": 10}, "events": []}
    monkeypatch.setattr(supervisor, "run_process", lambda *a, **k: {
        "status": "ok", "stdout": json.dumps(payload), "stderr": "", "returncode": 0,
        "wall_ms": 500,
    })
    checked = []
    monkeypatch.setattr(supervisor, "session_quiescent",
                        lambda role, tag: checked.append(role) or True)
    result = supervisor.run_opportunity("join_selective", 20, 1000,
                                        "mqch_" + "d" * 24)
    assert checked == ["primary", "shadow"]
    assert result["status"] == "nonpositive_full_cost"
    assert result["selected"] is None


def test_opportunity_fails_closed_if_either_database_not_quiescent(monkeypatch):
    monkeypatch.setattr(supervisor, "run_process", lambda *a, **k: {
        "status": "timeout", "stdout": "", "stderr": "", "returncode": None, "wall_ms": 500,
    })
    monkeypatch.setattr(supervisor, "session_quiescent", lambda role, tag: role == "primary")
    result = supervisor.run_opportunity("join_selective", 20, 1000,
                                        "mqch_" + "e" * 24)
    assert result["status"] == "cleanup_unverified"
    assert result["selected"] is None


def test_opportunity_retains_events_on_timeout(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"

    def child(*args, **kwargs):
        with Journal(path) as journal:
            journal.append({"kind": "opportunity_start", "query_id": "join_selective"})
            journal.append({"phase": "start", "kind": "plan", "name": None})
        return {"status": "timeout", "stdout": "", "wall_ms": 100,
                "returncode": None, "stderr": ""}

    monkeypatch.setattr(supervisor, "run_process", child)
    monkeypatch.setattr(supervisor, "session_quiescent", lambda *a: True)
    result = supervisor.run_opportunity("join_selective", 20, 1000,
                                        "mqch_" + "f" * 24, journal_path=path)
    assert result["status"] == "timeout"
    assert len(result["journal"]) == 2


def test_successful_opportunity_rejects_mismatched_journal(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"

    def child(*args, **kwargs):
        with Journal(path) as journal:
            journal.append({"kind": "opportunity_start", "query_id": "join_selective"})
            journal.append({"kind": "opportunity_result", "result": {"status": "different"}})
        return {"status": "ok", "stdout": json.dumps({"status": "rejected"}),
                "wall_ms": 100, "returncode": 0, "stderr": ""}

    monkeypatch.setattr(supervisor, "run_process", child)
    monkeypatch.setattr(supervisor, "session_quiescent", lambda *a: True)
    result = supervisor.run_opportunity("join_selective", 20, 1000,
                                        "mqch_" + "f" * 24, journal_path=path)
    assert result["status"] == "invalid_checkpoint"


def test_opportunity_charges_journal_verification_before_promotion(tmp_path, monkeypatch):
    clock = [0.0]
    payload = {"status": "accepted", "selected": "join:nestloop-only",
               "decision": {"accepted": True, "saving_ms": 10}, "events": []}
    monkeypatch.setattr(supervisor, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(supervisor, "run_process", lambda *a, **k: {
        "status": "ok", "stdout": json.dumps(payload), "stderr": "", "returncode": 0,
        "wall_ms": 100,
    })
    monkeypatch.setattr(supervisor, "session_quiescent", lambda *a: True)

    def read(path):
        clock[0] = 0.6
        return [{"event": {"kind": "opportunity_start", "query_id": "join_selective"}},
                {"event": {"kind": "opportunity_result", "result": payload}}]

    monkeypatch.setattr(supervisor, "read_journal", read)
    result = supervisor.run_opportunity("join_selective", 20, 1000,
                                        "mqch_" + "1" * 24, journal_path=tmp_path / "log")
    assert result["status"] == "nonpositive_full_cost"
    assert result["cost_ms"] == 600


def test_final_accounting_cannot_cross_profitability_boundary(monkeypatch):
    times = iter([0.0, 0.1, 0.15, 0.25])
    monkeypatch.setattr(supervisor, "perf_counter", lambda: next(times))
    payload = {"status": "accepted", "selected": "join:nestloop-only",
               "decision": {"accepted": True, "saving_ms": 10}, "events": []}
    monkeypatch.setattr(supervisor, "run_process", lambda *a, **k: {
        "status": "ok", "stdout": json.dumps(payload), "stderr": "", "returncode": 0,
        "wall_ms": 100,
    })
    monkeypatch.setattr(supervisor, "session_quiescent", lambda *a: True)
    result = supervisor.run_opportunity("join_selective", 20, 1000, "mqch_" + "2" * 24)
    assert result["status"] == "nonpositive_full_cost"
    assert result["selected"] is None
