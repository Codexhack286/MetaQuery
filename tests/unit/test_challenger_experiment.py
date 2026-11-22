import pytest

from experiments.challenger import experiment
from experiments.challenger.journal import read_journal


def test_experiment_records_seeds_and_preserves_output(tmp_path, monkeypatch):
    calls = []

    def fake_block(path, queries, horizon, cap, seed, preflight, opportunity, execute):
        calls.append((path.name, queries, horizon, cap, seed))
        return {"status": "complete", "queries": []}

    monkeypatch.setattr(experiment, "run_block", fake_block)
    result = experiment.run_experiment(tmp_path / "run", blocks=2, horizon=2, cap_ms=5000)
    assert result["status"] == "complete"
    assert [c[-1] for c in calls] == [42, 43]
    events = read_journal(tmp_path / "run" / "experiment.jsonl")
    assert events[-1]["event"]["kind"] == "experiment_end"
    with pytest.raises(FileExistsError):
        experiment.run_experiment(tmp_path / "run", blocks=1, horizon=2, cap_ms=5000)


def test_incomplete_block_stops_experiment(tmp_path, monkeypatch):
    calls = []

    def fake_block(*args):
        calls.append(args)
        return {"status": "incomplete", "queries": []}

    monkeypatch.setattr(experiment, "run_block", fake_block)
    result = experiment.run_experiment(tmp_path / "run", blocks=2, horizon=2, cap_ms=5000)
    assert result["status"] == "incomplete"
    assert len(calls) == 1
