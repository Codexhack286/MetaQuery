"""Immutable protocol, provenance, durable checkpoints and disjoint wall economics."""
from __future__ import annotations

import hashlib
import io
import json
import math
import subprocess
import tarfile
import time
from pathlib import Path

from benchmarks.job.official import QUERY_NAMES, digest, verify_assets

VERSION = "job-production-first-round-v1"
PROTOCOL_PATH = Path(__file__).with_name("protocol.json")
# Independent constants, not a file that can be edited to redefine validation.
EXPECTED = {
    "protocol_version": VERSION, "runtime_commit": "15beb27",
    "job_revision": "a39603662e023e449cb2121997a5034df9e02ebf",
    "asset_manifest_sha256": "7ebf2ffe7c5ced3e1f985ea3717e0383df0c19c14aad17815e80d58fc8ea876a",
    "archive_sha256": "25f9d893c54f903366e0c263f88db0d429dbc2b159d4987ebc1e203242a7e988",
    "seed": 42, "collection_seconds": 7200, "primary_seconds": 45,
    "opportunity_seconds": 1800, "cleanup_seconds": 60, "admission_samples": 3,
    "heldout_pairs": 3, "decision_horizon": 20, "projection_horizons": [20, 100, 500],
    "frequency_per_min": 60.0, "gate_latency_ms": 500.0,
    "gate_frequency_per_min": 5.0, "portfolio_size": 8, "validation_candidates": 3,
    "validation_repetitions": 3, "minimum_effect": .05, "validation_seconds": 30.0,
    "policy_ttl_seconds": 600.0, "rollback_observations": 3,
}


def protocol_hash(protocol: dict) -> str:
    body = {k: v for k, v in protocol.items() if k != "protocol_hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_protocol(protocol: dict) -> None:
    body = {k: v for k, v in protocol.items() if k != "protocol_hash"}
    if body != EXPECTED or (protocol.get("protocol_hash", protocol_hash(body)) != protocol_hash(body)):
        raise ValueError("Protocol differs from approved frozen configuration")


def checkpoint(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, allow_nan=False, default=str), encoding="utf-8")
    for attempt in range(6):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(.02)


def baseline_runtime() -> dict[str, bytes]:
    data = subprocess.check_output(["git", "archive", "15beb27", "adaptivedb"])
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        return {m.name: archive.extractfile(m).read()
                for m in archive if m.isfile() and m.name.endswith(".py")}


def runtime_sources() -> dict:
    baseline = baseline_runtime()
    paths = {p.as_posix(): p for p in Path("adaptivedb").rglob("*.py")}
    if set(paths) != set(baseline):
        raise ValueError("Frozen runtime inventory changed")
    for name, path in paths.items():
        current = path.read_bytes().replace(b"\r\n", b"\n")
        frozen = baseline[name].replace(b"\r\n", b"\n")
        if path.is_symlink() or current != frozen:
            raise ValueError(f"Frozen runtime content changed: {name}")
    return {name: digest(path) for name, path in sorted(paths.items())}


def harness_sources() -> dict:
    paths = sorted(Path("experiments/job_bounded").glob("*.py"))
    paths += [Path("benchmarks/job/official.py")]
    return {p.as_posix(): digest(p) for p in paths}


def frozen_settings(settings) -> dict:
    controller = settings.controller
    gate = settings.gate
    actual = {
        "gate_latency_ms": gate.latency_threshold_ms,
        "gate_frequency_per_min": gate.frequency_threshold,
        "portfolio_size": controller.candidate_portfolio_size,
        "validation_candidates": controller.max_validation_candidates,
        "validation_repetitions": controller.validation_repetitions,
        "decision_horizon": controller.expected_repetitions,
        "minimum_effect": gate.min_net_benefit_ratio,
        "validation_seconds": settings.shadow.timeout_sec,
        "policy_ttl_seconds": controller.policy_ttl_sec,
        "rollback_observations": controller.rollback_consecutive_observations,
    }
    if str(gate.mode.value) != "rule_based" or any(actual[k] != EXPECTED[k] for k in actual):
        raise ValueError("Effective decision settings differ from frozen defaults")
    return actual


def verify_source_snapshot(sources: dict) -> None:
    if not sources:
        raise ValueError("Missing source snapshot")
    for name, checksum in sources.items():
        path = Path(name)
        if (not path.is_file() or path.is_symlink()
                or digest(path) != checksum):
            raise ValueError(f"Source changed after freezing: {name}")


def verify_frozen_inputs(protocol: dict, assets: Path) -> dict:
    validate_protocol(protocol)
    if digest(assets / "manifest.json") != protocol["asset_manifest_sha256"]:
        raise ValueError("Frozen asset manifest changed")
    manifest = verify_assets(assets)
    if manifest["files"]["imdb.tgz"] != protocol["archive_sha256"]:
        raise ValueError("Frozen archive differs")
    from adaptivedb.candidate_search.catalogue import CANDIDATE_TEMPLATES
    return {
        "protocol": protocol, "protocol_hash": protocol_hash(protocol),
        "asset_manifest_sha256": digest(assets / "manifest.json"),
        "asset_manifest_text": (assets / "manifest.json").read_text(encoding="utf-8"),
        "query_inventory": list(QUERY_NAMES),
        "sql_hashes": {name[:-4]: manifest["files"][f"queries/{name}"] for name in QUERY_NAMES},
        "runtime_sources": runtime_sources(), "harness_sources": harness_sources(),
        "catalogue": CANDIDATE_TEMPLATES,
    }


def reconcile_costs(intervals: list[dict]) -> dict:
    totals = {"P_ms": 0., "S_ms": 0., "E_ms": 0.}
    previous = None
    for interval in sorted(intervals, key=lambda x: x["start_ns"]):
        start, end = interval["start_ns"], interval["end_ns"]
        if (not isinstance(start, int) or not isinstance(end, int) or start < 0
                or end < start or (previous is not None and start < previous)
                or interval["bucket"] not in ("P", "S", "E")):
            raise ValueError("Negative, overlapping or malformed cost intervals")
        totals[interval["bucket"] + "_ms"] += (end - start) / 1_000_000
        previous = end
    return {**totals, "attributed_ms": sum(totals.values())}


def project(saving_ms: float | None, costs: dict, status: str) -> dict:
    values = [costs[k] for k in ("P_ms", "S_ms", "E_ms")]
    if any(not math.isfinite(v) or v < 0 for v in values):
        raise ValueError("Invalid paid costs")
    result = {f"H{h}": None for h in (20, 100, 500)}
    result.update(break_even_deployment=None, break_even_study=None)
    if saving_ms is not None and not math.isfinite(saving_ms):
        raise ValueError("Nonfinite saving")
    if status not in ("evaluable", "unpromoted") or saving_ms is None:
        return result
    if status == "unpromoted" and saving_ms != 0:
        raise ValueError("A rejected policy cannot have recurring configuration savings")
    deployment = values[0] + values[1]
    study = deployment + values[2]
    for horizon in (20, 100, 500):
        result[f"H{horizon}"] = {
            "deployment_ms": horizon * saving_ms - deployment,
            "study_ms": horizon * saving_ms - study,
        }
    if saving_ms > 0:
        result["break_even_deployment"] = math.floor(deployment / saving_ms) + 1
        result["break_even_study"] = math.floor(study / saving_ms) + 1
    return result
