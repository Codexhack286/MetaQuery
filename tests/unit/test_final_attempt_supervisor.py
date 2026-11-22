import json

from experiments.challenger.journal import Journal
from experiments.final_attempt import supervisor


def request(path, kind="opportunity"):
    return {"tag": "mqch_" + "a" * 24, "kind": kind, "query_id": "join_selective",
            "horizon": 20, "seed": 52, "selected": None, "journal_path": str(path)}


def test_timeout_retains_journal_but_never_promotes(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"

    def fake(*args, **kwargs):
        with Journal(path) as journal:
            journal.append({"kind": "worker_start"})
        return {"status": "timeout", "stdout": "", "wall_ms": 100, "returncode": None}

    monkeypatch.setattr(supervisor, "run_process", fake)
    monkeypatch.setattr(supervisor, "session_quiescent", lambda *a: True)
    result = supervisor.run_worker(request(path))
    assert result["status"] == "timeout"
    assert result["selected"] is None
    assert len(result["journal"]) == 1


def test_worker_result_must_match_journal(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"
    r = request(path)

    def fake(*args, **kwargs):
        with Journal(path) as journal:
            journal.append({"kind": "worker_start", "query_id": r["query_id"],
                            "horizon": 20, "seed": 52, "operation": "opportunity",
                            "selected": None})
            journal.append({"kind": "worker_result", "result": {"status": "different"}})
        return {"status": "ok", "stdout": json.dumps({"status": "accepted"}),
                "wall_ms": 100, "returncode": 0}

    monkeypatch.setattr(supervisor, "run_process", fake)
    monkeypatch.setattr(supervisor, "session_quiescent", lambda *a: True)
    assert supervisor.run_worker(r)["status"] == "invalid_checkpoint"


def test_smoke_evaluation_is_shortened_but_journal_checked(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"
    r = {**request(path, "smoke_evaluation"), "pairs": 2, "expected": [1, "x"]}
    samples = [{"index": index, "method": method, "status": "ok", "rows": 1,
                "result_hash": "x", "wall_ms": 1}
               for index, method in [(0, "native"), (0, "policy"),
                                     (1, "policy"), (1, "native")]]
    payload = {"status": "smoke_complete", "samples": samples}

    def fake(*args, **kwargs):
        with Journal(path) as journal:
            journal.append({"kind": "worker_start", "query_id": r["query_id"],
                            "horizon": 20, "seed": 52,
                            "operation": "smoke_evaluation", "selected": None})
            for sample in samples:
                journal.append({"kind": "sample_start", "index": sample["index"],
                                "method": sample["method"], "name": None})
                journal.append({"kind": "sample_end", "sample": sample})
            journal.append({"kind": "worker_result", "result": payload})
        return {"status": "ok", "stdout": json.dumps(payload), "wall_ms": 100}

    monkeypatch.setattr(supervisor, "run_process", fake)
    monkeypatch.setattr(supervisor, "session_quiescent", lambda *a: True)
    result = supervisor.run_worker(r)
    assert result["status"] == "smoke_complete"
    assert len(result["journal"]) == 10


def test_either_database_must_be_quiescent(tmp_path, monkeypatch):
    monkeypatch.setattr(supervisor, "run_process",
                        lambda *a, **k: {"status": "timeout", "stdout": "", "wall_ms": 100})
    monkeypatch.setattr(supervisor, "session_quiescent", lambda role, tag: role == "primary")
    assert supervisor.run_worker(request(tmp_path / "e"))["status"] == "cleanup_unverified"


def test_evaluation_refuses_missing_start_event(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"
    r = request(path, "evaluation")
    sample = {"index": 0, "method": "native", "status": "ok"}
    payload = {"status": "complete", "samples": [sample]}

    def fake(*args, **kwargs):
        with Journal(path) as journal:
            journal.append({"kind": "worker_start", "query_id": r["query_id"], "horizon": 20,
                            "seed": 52, "operation": "evaluation", "selected": None})
            journal.append({"kind": "sample_end", "sample": sample})
            journal.append({"kind": "worker_result", "result": payload})
        return {"status": "ok", "stdout": json.dumps(payload), "wall_ms": 100}

    monkeypatch.setattr(supervisor, "run_process", fake)
    monkeypatch.setattr(supervisor, "session_quiescent", lambda *a: True)
    assert supervisor.run_worker(r)["status"] == "invalid_checkpoint"
