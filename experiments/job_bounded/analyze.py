"""Offline, coverage-qualified projections; never claims realized profitability."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from statistics import median

from benchmarks.job.official import QUERY_NAMES

from .contracts import (
    VERSION,
    checkpoint,
    project,
    protocol_hash,
    reconcile_costs,
    validate_protocol,
    verify_source_snapshot,
)
from .runner import worker_intervals

UNPROMOTED = {"gate_skip", "heuristic_skip", "rejected"}
# The analyzer cannot authenticate fixes to itself: its hash was frozen at
# collection time, so a post-run bug fix would otherwise invalidate the run.
# Worker/runner/contracts/official.py remain fully verified.
ANALYZER_SOURCE = "experiments/job_bounded/analyze.py"
# Parent phase spans use GetTickCount64 (15.625 ms) on Windows; grouped
# high-resolution arm walls may exceed a coarse span by up to one tick.
PARENT_CLOCK_MS = 16.0


def economics(record: dict) -> dict:
    costs = record["costs"]
    outcome = record.get("search", {}).get("decision", {}).get("outcome", record["status"])
    saving, qualification = None, "unevaluable"
    evaluation = record["evaluation"]
    if record["status"] in UNPROMOTED:
        if evaluation.get("samples") or costs["E_ms"] != 0:
            raise ValueError("Rejected/ungated query has unexplained evaluation expense")
        saving, qualification = 0., "unpromoted"
    elif record["status"] == "promoted" and evaluation["status"] == "evaluable":
        samples = evaluation["samples"]
        policies = record["search"].get("policies", [])
        final = evaluation.get("final_policy", {})
        if (len(samples) == 6 and len(policies) == 1 and final.get("status") == "active"
                and final.get("policy_id") == policies[0]["policy_id"]):
            policy_id = policies[0]["policy_id"]
            pairs = {}
            ids = set()
            reference = record["admission"][0]["rows"], record["admission"][0]["result_hash"]
            valid = outcome == "promoted"
            for sample in samples:
                index, branch = sample.get("pair_index"), sample.get("branch")
                expected_id = f"{record['query_id']}/heldout/{index}/{branch}"
                if (index not in (0, 1, 2) or branch not in ("native", "policy")
                        or sample.get("sample_id") != expected_id or expected_id in ids
                        or sample["status"] != "ok"
                        or (sample.get("rows"), sample.get("result_hash")) != reference
                        or sample.get("rolled_back")
                        or sample.get("policy_id") != (policy_id if branch == "policy" else None)
                        or not math.isfinite(sample.get("wall_ms", float("nan")))
                        or sample["wall_ms"] < 0):
                    valid = False
                    break
                ids.add(expected_id)
                pairs.setdefault(index, {})[branch] = sample["wall_ms"]
            if valid and len(pairs) == 3 and all(len(pair) == 2 for pair in pairs.values()):
                if sum(s["wall_ms"] for s in samples) > costs["E_ms"] + PARENT_CLOCK_MS:
                    raise ValueError("Evaluation wall expense is missing")
                saving = median(p["native"] - p["policy"] for p in pairs.values())
                qualification = "evaluable"
    return {
        "query_id": record["query_id"], "production_outcome": outcome,
        "qualification": qualification, "saving_ms": saving,
        "projection": project(saving, costs, qualification),
    }


def verify_manifest(manifest: dict, assets: Path | None = None) -> None:
    protocol = manifest["protocol"]
    validate_protocol(protocol)
    if manifest["protocol_hash"] != protocol_hash(protocol):
        raise ValueError("Protocol hash mismatch")
    text = manifest["asset_manifest_text"]
    if assets is None:
        # Snapshots that stored the exact manifest bytes authenticate directly.
        if hashlib.sha256(text.encode()).hexdigest() != protocol["asset_manifest_sha256"]:
            raise ValueError("Asset manifest text is not authenticated by the frozen hash")
    else:
        # Older snapshots used text mode, which normalizes CRLF to LF. Anchor
        # them to the pinned raw file and compare newline-normalized content.
        raw = (assets / "manifest.json").read_bytes()
        if manifest["asset_manifest_sha256"] != protocol["asset_manifest_sha256"]:
            raise ValueError("Run manifest pin differs from frozen protocol")
        if hashlib.sha256(raw).hexdigest() != protocol["asset_manifest_sha256"]:
            raise ValueError("Asset manifest file is not authenticated by the frozen hash")
        if raw.decode("utf-8").replace("\r\n", "\n") != text.replace("\r\n", "\n"):
            raise ValueError("Asset manifest text is not authenticated by the frozen file")
    assets_manifest = json.loads(text)
    expected_sql = {name[:-4]: assets_manifest["files"][f"queries/{name}"]
                    for name in QUERY_NAMES}
    if manifest["sql_hashes"] != expected_sql or manifest["query_inventory"] != list(QUERY_NAMES):
        raise ValueError("SQL inventory/hash differs from authenticated assets")
    if (assets_manifest["revision"] != protocol["job_revision"]
            or assets_manifest["files"]["imdb.tgz"] != protocol["archive_sha256"]):
        raise ValueError("Archive/revision identity mismatch")
    verify_source_snapshot(manifest["runtime_sources"])
    verify_source_snapshot({
        name: checksum for name, checksum in manifest["harness_sources"].items()
        if name != ANALYZER_SOURCE
    })


def validate_record(record: dict, manifest: dict, sample_ids: set) -> None:
    qid = record["query_id"]
    if record.get("protocol_version") != VERSION or record["sql_sha256"] != manifest["sql_hashes"][qid]:
        raise ValueError("Query protocol/SQL identity mismatch")
    if record["family_id"] != re.match(r"\d+", qid)[0]:
        raise ValueError("Invalid JOB family grouping")
    for sample in record["admission"] + record["evaluation"].get("samples", []):
        if sample["sample_id"] in sample_ids:
            raise ValueError("Duplicated sample identity")
        sample_ids.add(sample["sample_id"])
        if not sample["sample_id"].startswith(qid + "/"):
            raise ValueError("Sample belongs to a different query")
        if sample["status"] == "ok":
            if (not re.fullmatch("[0-9a-f]{64}", sample.get("result_hash", ""))
                    or not isinstance(sample.get("rows"), int) or sample["rows"] < 0
                    or not math.isfinite(sample.get("query_ms", float("nan")))
                    or sample["query_ms"] < 0
                    or not math.isfinite(sample.get("wall_ms", float("nan")))
                    or sample["wall_ms"] < sample["query_ms"]):
                raise ValueError("Missing/invalid completed sample evidence")
        elif sample["status"] == "statement_timeout" and (
            sample.get("query_ms") is not None or sample.get("result_hash") is not None
        ):
            raise ValueError("Timeout must not become a completed latency/hash")
    expected_intervals = []
    admitted_samples = []
    opportunities = []
    for run in record["worker_runs"]:
        if run["mode"] not in ("admission", "opportunity"):
            raise ValueError("Unknown worker mode")
        expected_intervals += worker_intervals(qid, run["mode"], run)
        if run["status"] == "ok" and run["result"] is not None:
            if run["mode"] == "admission":
                admitted_samples.append(run["result"])
            else:
                opportunities.append(run["result"])
    if admitted_samples != record["admission"]:
        raise ValueError("Admission samples differ from paid worker evidence")
    expected_intervals += record.get("parent_intervals", [])
    if record["intervals"] != expected_intervals:
        raise ValueError("Cost intervals differ from worker phase boundaries")
    expected_costs = reconcile_costs(expected_intervals)
    if any(not math.isclose(expected_costs[k], record["costs"].get(k, -1),
                            abs_tol=.001, rel_tol=0) for k in expected_costs):
        raise ValueError("Saved paid costs do not reconcile")
    if record["status"] in UNPROMOTED | {"promoted"}:
        if len(record["admission"]) != 3 or any(s["status"] != "ok" for s in record["admission"]):
            raise ValueError("Decision without three fresh admission samples")
        if len({(s["rows"], s["result_hash"]) for s in record["admission"]}) != 1:
            raise ValueError("Unstable admission reference")
        if len(opportunities) != 1:
            raise ValueError("Completed decision without exactly one paid first-round worker")
        source = opportunities[0]
        if source.get("query_id") != qid or source.get("status") != record["status"]:
            raise ValueError("Decision differs from worker outcome")
        if any(source.get(key) != record[key] for key in ("gate", "search", "evaluation")):
            raise ValueError("Decision/evaluation differs from raw worker result")


def summarize(run_dir: Path, assets: Path | None = None) -> dict:
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    data = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
    verify_manifest(manifest, assets)
    queries = data["queries"]
    names = [q["query_id"] + ".sql" for q in queries]
    if len(names) != 113 or set(names) != set(QUERY_NAMES):
        raise ValueError("Report must retain all 113 JOB query identities")
    ids = set()
    rows = []
    intervals = []
    for query in queries:
        validate_record(query, manifest, ids)
        rows.append(economics(query))
        intervals += query["intervals"]
    paid = reconcile_costs(intervals)
    duration_ms = (data["collection_end_ns"] - data["collection_start_ns"]) / 1_000_000
    if paid["attributed_ms"] > duration_ms + .001:
        raise ValueError("Paid worker wall exceeds collection wall")
    if any(q["worker_runs"] for q in queries) and not math.isclose(
        paid["attributed_ms"], duration_ms, abs_tol=.001, rel_tol=0
    ):
        raise ValueError("Unrecorded collection overhead")
    evaluable = [row for row in rows if row["saving_ms"] is not None]
    whole = None
    if len(evaluable) == 113 and data["status"] == "complete":
        whole = {f"H{h}": {
            "deployment_ms": sum(row["projection"][f"H{h}"]["deployment_ms"] for row in rows),
            "study_ms": sum(row["projection"][f"H{h}"]["study_ms"] for row in rows),
        } for h in (20, 100, 500)}
    return {
        "protocol_version": VERSION, "kind": "projected_not_realized",
        "collection_status": data["status"], "query_count": 113,
        "family_count": len({q["family_id"] for q in queries}),
        "outcomes": dict(Counter(q["status"] for q in queries)),
        "evaluable_queries": len(evaluable), "paid_cost_ms": paid,
        "unattributed_collection_ms": duration_ms - paid["attributed_ms"],
        "whole_workload_projection": whole, "queries": rows,
        "limitations": [
            "One block; three fresh pairs; no inferential confidence intervals",
            "Synthetic frequency60/min; query/fetch latency proxies telemetry averages",
            "First catalogue round only; not best-of25, PlanD, Bao or Lero",
            "Primary client and shadow server clocks differ",
            "Future H20/H100/H500 projections are correlated, not additive or realized",
            "Policy TTL600s; no horizon lifetime guarantee or free refresh assumed",
            "Acquisition and held-out evaluation costs are reported separately and together",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--assets", type=Path, default=None,
                        help="Pinned asset directory; required for snapshots that "
                             "stored LF-normalized manifest text")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError("Preserve existing analysis output")
    result = summarize(args.run, args.assets)
    args.output.mkdir(parents=True, exist_ok=False)
    checkpoint(args.output / "summary.json", result)
    print(json.dumps({k: result[k] for k in ("query_count", "evaluable_queries", "outcomes")}))


if __name__ == "__main__":
    main()
