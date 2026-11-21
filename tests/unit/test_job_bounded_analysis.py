"""Hand-calculated projections and tamper-resistant offline analysis."""
import copy
import hashlib
import json

import pytest

from benchmarks.job.official import QUERY_NAMES, TABLES
from experiments.job_bounded import analyze as a
from experiments.job_bounded import contracts as c


def promoted():
    samples = []
    for index, (native, policy) in enumerate(zip([10, 20, 100], [9, 1, 99], strict=True)):
        for branch, wall in (("native", native), ("policy", policy)):
            samples.append({"sample_id": f"1a/heldout/{index}/{branch}",
                            "pair_index": index, "branch": branch, "status": "ok",
                            "wall_ms": wall, "query_ms": .5, "rows": 1,
                            "result_hash": "a" * 64, "policy_id": "p" if branch == "policy" else None,
                            "rolled_back": False})
    return {"query_id": "1a", "status": "promoted",
            "admission": [{"rows": 1, "result_hash": "a" * 64}] * 3,
            "search": {"decision": {"outcome": "promoted"}, "policies": [{"policy_id": "p"}]},
            "costs": {"P_ms": 10, "S_ms": 20, "E_ms": 300},
            "evaluation": {"status": "evaluable", "samples": samples,
                           "final_policy": {"status": "active", "policy_id": "p"}}}


def test_median_paired_difference_not_difference_of_medians():
    result = a.economics(promoted())
    assert result["saving_ms"] == 1  # median(1,19,1), not median(native)-median(policy)=11.
    assert result["projection"]["H20"] == {"deployment_ms": -10, "study_ms": -310}
    assert result["projection"]["break_even_deployment"] == 31
    assert result["production_outcome"] == "promoted"  # Do not retroactively veto.


def test_high_resolution_arm_walls_tolerate_one_coarse_parent_clock_tick():
    record = promoted()
    walls = [4, 3, 4, 3, 4, 2]  # 20 ms of arms, paired saving stays 1 ms.
    for sample, wall in zip(record["evaluation"]["samples"], walls, strict=True):
        sample["wall_ms"] = wall
    record["costs"]["E_ms"] = 10  # Coarse GetTickCount64 span may under-report.
    assert a.economics(record)["saving_ms"] == 1
    record["costs"]["E_ms"] = 0  # 20 ms of evaluations cannot be free.
    with pytest.raises(ValueError, match="Evaluation wall"):
        a.economics(record)


@pytest.mark.parametrize("change", ["timeout", "missing_pair", "wrong_policy", "rollback", "inactive"])
def test_unevaluable_evidence_never_becomes_zero_or_positive_savings(change):
    record = promoted()
    if change == "timeout":
        record["evaluation"]["status"] = "heldout_timeout"
    elif change == "missing_pair":
        record["evaluation"]["samples"].pop()
    elif change == "wrong_policy":
        record["evaluation"]["samples"][1]["policy_id"] = "other"
    elif change == "rollback":
        record["evaluation"]["samples"][1]["rolled_back"] = True
    else:
        record["evaluation"]["final_policy"]["status"] = "expired"
    result = a.economics(record)
    assert result["saving_ms"] is None and result["projection"]["H500"] is None


def test_rejected_action_cannot_be_relabelled_using_sensitivity_horizon():
    record = promoted()
    record.update(status="rejected", search={"decision": {"outcome": "rejected"}},
                  evaluation={"status": "not_applicable", "samples": []},
                  costs={"P_ms": 10, "S_ms": 20, "E_ms": 0})
    result = a.economics(record)
    assert result["saving_ms"] == 0
    assert result["projection"]["H500"]["deployment_ms"] == -30
    assert result["production_outcome"] == "rejected"


def report_fixture(tmp_path, monkeypatch, timedout=None):
    source = tmp_path / "frozen.py"
    source.write_text("frozen")
    files = {f"queries/{name}": "b" * 64 for name in QUERY_NAMES}
    files.update({f"csv/{table}.csv": "c" * 64 for table in TABLES})
    files.update({name: "d" * 64 for name in ("schema.sql", "fkindexes.sql", "README.md")})
    files["imdb.tgz"] = c.EXPECTED["archive_sha256"]
    text = json.dumps({"status": "complete", "revision": c.EXPECTED["job_revision"], "files": files})
    asset_hash = hashlib.sha256(text.encode()).hexdigest()
    monkeypatch.setitem(c.EXPECTED, "asset_manifest_sha256", asset_hash)
    snapshot = {"protocol": copy.deepcopy(c.EXPECTED), "protocol_hash": c.protocol_hash(c.EXPECTED),
                "asset_manifest_text": text, "asset_manifest_sha256": asset_hash,
                "query_inventory": list(QUERY_NAMES),
                "sql_hashes": {name[:-4]: "b" * 64 for name in QUERY_NAMES},
                "runtime_sources": {str(source): hashlib.sha256(b"frozen").hexdigest()},
                "harness_sources": {str(source): hashlib.sha256(b"frozen").hexdigest()}}
    rows = []
    stamp = 0
    for name in QUERY_NAMES:
        qid = name[:-4]
        row = {"query_id": qid, "sql_sha256": "b" * 64, "protocol_version": c.VERSION,
               "family_id": "".join(ch for ch in qid if ch.isdigit()),
               "admission": [], "gate": {"admitted": False, "avg_latency_ms": 1},
               "search": {}, "evaluation": {"status": "not_applicable", "samples": []},
               "status": "gate_skip", "intervals": [], "worker_runs": []}
        for index in range(1 if qid == timedout else 3):
            start, end = stamp, stamp + 10_000_000
            sample = {"protocol_version": c.VERSION, "sample_id": f"{qid}/admission/{index}",
                      "status": "statement_timeout" if qid == timedout else "ok",
                      "wall_ms": 2}
            if qid != timedout:
                sample.update(rows=1, result_hash="a" * 64, query_ms=1, policy_id=None)
            row["admission"].append(sample)
            row["worker_runs"].append({"mode": "admission", "status": "ok",
                                      "started_ns": start, "ended_ns": end, "events": [],
                                      "result": sample})
            row["intervals"].append({"query_id": qid, "bucket": "P",
                                     "start_ns": start, "end_ns": end})
            stamp = end
        if qid == timedout:
            row["status"] = "admission_timeout"
        else:
            start, end = stamp, stamp + 10_000_000
            value = {key: copy.deepcopy(row[key]) for key in
                     ("query_id", "gate", "search", "evaluation", "status")}
            row["worker_runs"].append({"mode": "opportunity", "status": "ok",
                                      "started_ns": start, "ended_ns": end,
                                      "events": [], "result": value})
            row["intervals"].append({"query_id": qid, "bucket": "S",
                                     "start_ns": start, "end_ns": end})
            stamp = end
        row["costs"] = {"P_ms": 10 if qid == timedout else 30,
                        "S_ms": 0 if qid == timedout else 10, "E_ms": 0,
                        "attributed_ms": 10 if qid == timedout else 40}
        rows.append(row)
    data = {"protocol_version": c.VERSION, "status": "complete", "queries": rows,
            "collection_start_ns": 0, "collection_end_ns": stamp,
            "elapsed_seconds": stamp / 10**9}
    (tmp_path / "manifest.json").write_text(json.dumps(snapshot))
    (tmp_path / "results.json").write_text(json.dumps(data))
    return data, snapshot


def test_coverage_and_sunk_costs_remain_visible_when_one_query_is_censored(tmp_path, monkeypatch):
    report_fixture(tmp_path, monkeypatch, timedout="26c")
    result = a.summarize(tmp_path)
    assert result["query_count"] == 113 and result["family_count"] == 33
    assert result["evaluable_queries"] == 112
    assert result["whole_workload_projection"] is None
    assert result["paid_cost_ms"]["P_ms"] == 3370
    assert result["outcomes"]["admission_timeout"] == 1


def test_crlf_asset_manifest_authenticates_against_raw_file(tmp_path, monkeypatch):
    _, manifest = report_fixture(tmp_path, monkeypatch)
    lf_text = json.dumps(json.loads(manifest["asset_manifest_text"]), indent=2)
    manifest["asset_manifest_text"] = lf_text
    raw = lf_text.replace("\n", "\r\n").encode()
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "manifest.json").write_bytes(raw)
    raw_hash = hashlib.sha256(raw).hexdigest()
    monkeypatch.setitem(c.EXPECTED, "asset_manifest_sha256", raw_hash)
    manifest["protocol"]["asset_manifest_sha256"] = raw_hash
    manifest["protocol_hash"] = c.protocol_hash(manifest["protocol"])
    manifest["asset_manifest_sha256"] = raw_hash

    a.verify_manifest(manifest, assets)
    with pytest.raises(ValueError, match="authenticated"):
        a.verify_manifest(manifest)

    (assets / "manifest.json").write_bytes(
        raw.replace(b'"status": "complete"', b'"status": "incomplete"'))
    with pytest.raises(ValueError):
        a.verify_manifest(manifest, assets)


def test_analyzer_source_fix_does_not_invalidate_completed_run(tmp_path, monkeypatch):
    _, manifest = report_fixture(tmp_path, monkeypatch)
    manifest["harness_sources"][a.ANALYZER_SOURCE] = "0" * 64
    a.verify_manifest(manifest)


@pytest.mark.parametrize("change", ["missing", "duplicate", "cost", "sample", "source", "protocol", "sql"])
def test_forged_or_mixed_evidence_is_rejected(tmp_path, monkeypatch, change):
    data, manifest = report_fixture(tmp_path, monkeypatch)
    if change == "missing":
        data["queries"].pop()
    elif change == "duplicate":
        data["queries"][-1] = data["queries"][0]
    elif change == "cost":
        data["queries"][0]["costs"]["S_ms"] = 0
    elif change == "sample":
        data["queries"][0]["admission"][1]["sample_id"] = data["queries"][0]["admission"][0]["sample_id"]
    elif change == "source":
        (tmp_path / "frozen.py").write_text("changed")
    elif change == "sql":
        manifest["sql_hashes"]["1a"] = "e" * 64
    else:
        manifest["protocol"]["decision_horizon"] = 100
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    (tmp_path / "results.json").write_text(json.dumps(data))
    with pytest.raises(ValueError):
        a.summarize(tmp_path)
