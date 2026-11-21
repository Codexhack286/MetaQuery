import pytest

from experiments.challenger.collection import collect_query
from experiments.challenger.journal import read_journal


def test_collection_records_fresh_balanced_evaluation(tmp_path):
    output = tmp_path / "run"
    calls = []

    def opportunity(path):
        return {"status": "accepted", "selected": "join:nestloop-only", "cost_ms": 50}

    def execute(method, name, index):
        calls.append((method, name, index))
        return {"status": "ok", "rows": 1, "result_hash": "x",
                "wall_ms": 100 if method == "native" else 60}

    result = collect_query(output, "join_selective", 2, opportunity, execute)
    assert result["status"] == "complete"
    assert result["evaluation"]["net_ms"] == 30
    assert calls == [("native", None, 0), ("policy", "join:nestloop-only", 0),
                     ("policy", "join:nestloop-only", 1), ("native", None, 1)]
    events = [r["event"] for r in read_journal(output / "collection.jsonl")]
    assert events[-1]["kind"] == "result"
    assert sum(e["kind"] == "execution_end" for e in events) == 4
    with pytest.raises(FileExistsError):
        collect_query(output, "join_selective", 2, opportunity, execute)


def test_collection_preserves_timeout_without_claiming_net(tmp_path):
    def opportunity(path):
        return {"status": "timeout", "selected": None, "cost_ms": 100}

    def execute(*args):
        raise AssertionError("must not evaluate incomplete decision")

    result = collect_query(tmp_path / "run", "join_broad", 2, opportunity, execute)
    assert result["status"] == "incomplete"
    assert result["evaluation"] is None
    assert result["reason"] == "timeout"
