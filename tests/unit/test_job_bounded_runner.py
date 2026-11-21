"""Deadline and scheduling checks with no real DB/process workloads."""
import copy
import json
import random
import subprocess
import sys
import time
from pathlib import Path

import pytest

from benchmarks.job.official import QUERY_NAMES
from experiments.job_bounded import runner as r
from experiments.job_bounded.contracts import EXPECTED, VERSION


def event(seq, kind, stamp, **kwargs):
    return {"protocol_version": VERSION, "seq": seq, "query_id": "1a",
            "phase": "search", "kind": kind, "monotonic_ns": stamp, **kwargs}


def test_watchdog_distinguishes_validation_from_primary_deadline():
    watch = r.Watchdog("opportunity", "1a", 0, 7200 * 10**9)
    watch.observe(event(1, "validation_start", 0))
    assert watch.deadline_ns == 1800 * 10**9
    watch.observe(event(2, "validation_end", 30 * 10**9))
    watch.observe(event(3, "primary_start", 31 * 10**9, sample_id="arm"))
    assert watch.deadline_ns == 76 * 10**9
    assert watch.reason(76 * 10**9) == "client_deadline"
    watch.observe(event(4, "primary_end", 60 * 10**9, sample_id="arm"))
    assert watch.deadline_ns == 1800 * 10**9


def test_remaining_collection_time_wins_over_worker_budget():
    watch = r.Watchdog("opportunity", "1a", 100, 1000)
    assert watch.deadline_ns == 1000
    assert watch.reason(1000) == "collection_deadline"
    assert r.Watchdog("admission", "1a", 0, 10**15).deadline_ns == 45 * 10**9


def test_watchdog_rejects_event_identity_order_and_unmatched_primary():
    watch = r.Watchdog("opportunity", "1a", 0, 10**15)
    for bad in [event(2, "search_start", 0),
                {**event(1, "search_start", 0), "query_id": "2a"},
                event(1, "primary_end", 0, sample_id="missing")]:
        with pytest.raises(ValueError):
            watch.observe(bad)


def test_cost_partition_includes_open_evaluation_until_worker_exit():
    result = {"started_ns": 0, "ended_ns": 100_000_000,
              "events": [event(1, "evaluation_start", 40_000_000)]}
    costs = r.reconcile_costs(r.worker_intervals("1a", "opportunity", result))
    assert costs == {"P_ms": 0, "S_ms": 40, "E_ms": 60, "attributed_ms": 100}


def fake_collection(tmp_path, monkeypatch, timeout_first=False, crash=False, cap=False, overhead=False):
    calls, written = [], {}
    tick = [0]
    monkeypatch.setattr(r.time, "monotonic_ns", lambda: tick[0])
    snapshot = {"protocol": EXPECTED, "query_inventory": list(QUERY_NAMES),
                "sql_hashes": {name[:-4]: "hash" for name in QUERY_NAMES}}
    monkeypatch.setattr(r, "preflight", lambda *a: copy.deepcopy(snapshot))
    def save(path, obj):
        written.update({str(path): copy.deepcopy(obj)})
        if overhead:
            tick[0] += 1_000_000
    monkeypatch.setattr(r, "checkpoint", save)

    def supervise(request, *args):
        calls.append((request["mode"], request["query_id"]))
        start = tick[0]
        tick[0] += 7210 * 10**9 if cap else 10_000_000
        is_timeout = timeout_first and len(calls) == 1
        if request["mode"] == "admission":
            value = {"sample_id": request["sample_id"],
                     "status": "statement_timeout" if is_timeout else "ok"}
            if not is_timeout:
                value.update(rows=1, result_hash="stable", query_ms=100)
        else:
            value = {"query_id": request["query_id"], "status": "gate_skip",
                     "gate": {"admitted": False}, "search": {},
                     "evaluation": {"status": "not_applicable", "samples": []}}
        return {"status": "worker_failed" if crash else "ok", "result": value,
                "events": [], "started_ns": start, "ended_ns": tick[0],
                "cleanup": {"status": "quiescent", "elapsed_seconds": 0}}
    monkeypatch.setattr(r, "supervise", supervise)
    protocol = tmp_path / "protocol.json"
    protocol.write_text(json.dumps(EXPECTED))
    report = r.collect(tmp_path / "assets", tmp_path / "out", protocol)
    return report, calls, written


def test_admission_pass_finishes_before_search_with_predeclared_shuffle(tmp_path, monkeypatch):
    report, calls, _ = fake_collection(tmp_path, monkeypatch)
    expected = [name[:-4] for name in QUERY_NAMES]
    random.Random(42).shuffle(expected)
    assert calls[:3] == [("admission", expected[0])] * 3
    assert all(mode == "admission" for mode, _ in calls[:339])
    assert [qid for mode, qid in calls if mode == "opportunity"] == expected
    assert report["status"] == "complete" and len(report["queries"]) == 113
    assert all(q["costs"]["P_ms"] == 30 and q["costs"]["S_ms"] == 10
               for q in report["queries"])


def test_admission_timeout_stops_remaining_probes_but_keeps_query(tmp_path, monkeypatch):
    report, calls, _ = fake_collection(tmp_path, monkeypatch, timeout_first=True)
    first_id = calls[0][1]
    assert calls.count(("admission", first_id)) == 1
    assert ("opportunity", first_id) not in calls
    first = next(q for q in report["queries"] if q["query_id"] == first_id)
    assert first["status"] == "admission_timeout" and first["costs"]["P_ms"] == 10
    assert len(report["queries"]) == 113


@pytest.mark.parametrize("failure", ["crash", "cap"])
def test_worker_failure_or_global_cap_preserves_full_inventory(tmp_path, monkeypatch, failure):
    report, calls, _ = fake_collection(tmp_path, monkeypatch, **{failure: True})
    assert report["status"] == "incomplete" and len(report["queries"]) == 113
    assert len(calls) == 1
    pending = "not_attempted_budget" if failure == "cap" else "not_attempted_abort"
    assert any(q["status"] == pending for q in report["queries"])
    assert all(q["status"] != "promoted" for q in report["queries"])


def test_existing_output_refused_before_preflight(tmp_path, monkeypatch):
    output = tmp_path / "out"
    output.mkdir()
    monkeypatch.setattr(r, "preflight", lambda *a: pytest.fail("preflight must not run"))
    with pytest.raises(FileExistsError):
        r.collect(tmp_path, output, Path("unused"))


def test_cleanup_checks_only_exact_owned_tag_and_never_cancels(monkeypatch):
    calls = []

    def active(prefix):
        calls.append(prefix)
        return []
    monkeypatch.setattr(r, "tagged_backends", active)
    result = r.ensure_quiescent("mqjob_123456789abc_1a_a0")
    assert result["status"] == "quiescent"
    assert calls == ["mqjob_123456789abc_1a_a0"]
    with pytest.raises(ValueError):
        r.ensure_quiescent("adaptivedb")


def launch_dummy(monkeypatch, code):
    real_popen = subprocess.Popen
    children = []

    def popen(command, **kwargs):
        child = real_popen([sys.executable, "-c", code, command[-1]], **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(r.subprocess, "Popen", popen)

    def cleaned(prefix):
        assert children[-1].poll() is not None  # Kill/exit before backend checks.
        return {"status": "quiescent", "elapsed_seconds": 0}
    monkeypatch.setattr(r, "ensure_quiescent", cleaned)
    return children


def request():
    return {"query_id": "1a", "mode": "opportunity",
            "session_prefix": "mqjob_123456789abc_1a_o0"}


def test_real_parent_watchdog_kills_noncooperative_dummy_before_cleanup(tmp_path, monkeypatch):
    children = launch_dummy(monkeypatch, "import time; time.sleep(60)")
    started = time.monotonic()
    result = r.supervise(request(), tmp_path / "worker", time.monotonic_ns() + 300_000_000)
    assert result["status"] == "collection_deadline"
    assert children[0].poll() is not None
    assert time.monotonic() - started < 5


def test_worker_without_durable_sidecar_is_not_accepted(tmp_path, monkeypatch):
    launch_dummy(monkeypatch, (
        "import json,time; "
        "print(json.dumps(dict(protocol_version='job-production-first-round-v1',seq=1,"
        "query_id='1a',phase='search',kind='result',monotonic_ns=time.monotonic_ns(),"
        "result={'status':'gate_skip'})),flush=True)"
    ))
    result = r.supervise(request(), tmp_path / "worker", time.monotonic_ns() + 5 * 10**9)
    assert result["status"] == "invalid_checkpoint"


def test_final_parent_checkpoint_expense_is_not_left_cost_free(tmp_path, monkeypatch):
    report, _, _ = fake_collection(tmp_path, monkeypatch, overhead=True)
    paid = sum(q["costs"]["attributed_ms"] for q in report["queries"])
    actual = (report["collection_end_ns"] - report["collection_start_ns"]) / 1_000_000
    assert paid == actual
