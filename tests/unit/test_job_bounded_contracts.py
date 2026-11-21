"""Offline benchmark contract and cost accounting checks."""
import json
from pathlib import Path

import pytest

from experiments.job_bounded import contracts as c


def test_fixed_protocol_rejects_retuning():
    protocol = json.loads(Path("experiments/job_bounded/protocol.json").read_text())
    c.validate_protocol(protocol)
    for key, value in (("seed", 43), ("collection_seconds", 7201),
                       ("decision_horizon", 100), ("admission_samples", 1)):
        changed = {**protocol, key: value}
        with pytest.raises(ValueError):
            c.validate_protocol(changed)


def test_projection_pays_both_cost_boundaries_and_strict_break_even():
    costs = {"P_ms": 10, "S_ms": 20, "E_ms": 60}
    result = c.project(2, costs, "evaluable")
    assert result["H20"] == {"deployment_ms": 10, "study_ms": -50}
    assert result["break_even_deployment"] == 16
    assert result["break_even_study"] == 46
    assert result["H100"] == {"deployment_ms": 170, "study_ms": 110}
    assert c.project(None, costs, "heldout_timeout")["H20"] is None
    assert c.project(-2, costs, "evaluable")["break_even_deployment"] is None
    assert c.project(0, costs, "evaluable")["H20"]["deployment_ms"] == -30


def test_disjoint_costs_reconcile_without_double_counting():
    records = [
        {"query_id": "1a", "bucket": "P", "start_ns": 0, "end_ns": 10_000_000},
        {"query_id": "1a", "bucket": "S", "start_ns": 20_000_000, "end_ns": 40_000_000},
        {"query_id": "1a", "bucket": "E", "start_ns": 40_000_000, "end_ns": 100_000_000},
    ]
    assert c.reconcile_costs(records) == {
        "P_ms": 10, "S_ms": 20, "E_ms": 60, "attributed_ms": 90,
    }
    with pytest.raises(ValueError):
        c.reconcile_costs(records + [records[0]])
    with pytest.raises(ValueError):
        c.reconcile_costs([{"query_id": "1a", "bucket": "S",
                            "start_ns": 2, "end_ns": 1}])


def test_checkpoint_retries_windows_lock_without_destroying_previous(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    path.write_text('{"old": true}')
    replace = Path.replace
    attempts = []
    sleeps = []

    def locked(source, target):
        attempts.append(1)
        if len(attempts) < 3:
            raise PermissionError("reader lock")
        return replace(source, target)

    monkeypatch.setattr(Path, "replace", locked)
    monkeypatch.setattr(c.time, "sleep", sleeps.append)
    c.checkpoint(path, {"new": True})
    assert json.loads(path.read_text()) == {"new": True}
    assert sleeps == [.02, .02]

    def always_locked(*args):
        attempts.append(1)
        raise PermissionError("locked")

    monkeypatch.setattr(Path, "replace", always_locked)
    attempts.clear()
    with pytest.raises(PermissionError):
        c.checkpoint(path, {"discard": True})
    assert len(attempts) == 6  # First attempt plus five bounded retries.
    assert json.loads(path.read_text()) == {"new": True}


@pytest.mark.parametrize("saving", [float("nan"), float("inf")])
def test_nonfinite_projection_rejected(saving):
    with pytest.raises(ValueError):
        c.project(saving, {"P_ms": 1, "S_ms": 1, "E_ms": 0}, "evaluable")


def test_source_freeze_rejects_modified_and_extra_runtime_files(tmp_path, monkeypatch):
    (tmp_path / "adaptivedb").mkdir()
    (tmp_path / "adaptivedb/a.py").write_text("original\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(c, "baseline_runtime", lambda: {"adaptivedb/a.py": b"original\n"})
    assert c.runtime_sources()["adaptivedb/a.py"]
    (tmp_path / "adaptivedb/a.py").write_text("changed\n")
    with pytest.raises(ValueError, match="runtime"):
        c.runtime_sources()
    (tmp_path / "adaptivedb/a.py").write_text("original\n")
    (tmp_path / "adaptivedb/extra.py").write_text("extra\n")
    with pytest.raises(ValueError):
        c.runtime_sources()


def test_source_freeze_compares_line_endings_symmetrically(tmp_path, monkeypatch):
    """A checkout may normalize CRLF blobs to LF; git content is still identical."""
    (tmp_path / "adaptivedb").mkdir()
    (tmp_path / "adaptivedb/a.py").write_bytes(b"original\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(c, "baseline_runtime", lambda: {"adaptivedb/a.py": b"original\r\n"})
    assert c.runtime_sources()["adaptivedb/a.py"]
    (tmp_path / "adaptivedb/a.py").write_bytes(b"original \n")
    with pytest.raises(ValueError, match="runtime"):
        c.runtime_sources()


def test_frozen_manifest_mismatch_stops_before_runtime_use(tmp_path, monkeypatch):
    protocol = json.loads(Path("experiments/job_bounded/protocol.json").read_text())
    (tmp_path / "manifest.json").write_text("{}")
    monkeypatch.setattr(c, "verify_assets", lambda _: {})
    with pytest.raises(ValueError, match="manifest"):
        c.verify_frozen_inputs(protocol, tmp_path)
