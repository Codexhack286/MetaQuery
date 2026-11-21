import json

from experiments.challenger import supervisor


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
