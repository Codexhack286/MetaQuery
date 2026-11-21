"""Transparent, isolated observations around the frozen production controller."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import time
from pathlib import Path
from statistics import mean

import psycopg
from pydantic import PrivateAttr

from adaptivedb.config import Settings, get_settings
from adaptivedb.controller.promotion_controller import PromotionController
from adaptivedb.orchestrator import Orchestrator
from adaptivedb.telemetry.models import QueryPatternStats, TelemetrySnapshot
from adaptivedb.validator.models import ValidationStatus
from benchmarks.job.official import DATABASES, QUERY_NAMES, digest, validate_admin_route

from .contracts import (
    EXPECTED,
    VERSION,
    checkpoint,
    frozen_settings,
    runtime_sources,
    validate_protocol,
    verify_source_snapshot,
)


class IntegrityStop(BaseException):
    """Must escape the production validator's broad Exception handler."""


class ReplaySettings(Settings):
    _primary = PrivateAttr()
    _replica = PrivateAttr()
    _controller = PrivateAttr()
    _gate = PrivateAttr()
    _shadow = PrivateAttr()

    @property
    def postgres(self):
        return self._primary

    @property
    def shadow_postgres(self):
        return self._replica

    @property
    def controller(self):
        return self._controller

    @property
    def gate(self):
        return self._gate

    @property
    def shadow(self):
        return self._shadow


def isolated_settings(run_dir: Path, query_id: str) -> Settings:
    if f"{query_id}.sql" not in QUERY_NAMES:
        raise ValueError("Unapproved JOB query identity")
    source = get_settings()
    frozen_settings(source)
    primary, replica = source.postgres, source.shadow_postgres
    validate_admin_route(primary.dsn, "primary")
    validate_admin_route(replica.dsn, "shadow")
    settings = ReplaySettings(**source.model_dump())
    settings._primary = primary.model_copy(update={"db": DATABASES["primary"]}, deep=True)
    settings._replica = replica.model_copy(update={"db": DATABASES["shadow"]}, deep=True)
    settings._controller = source.controller.model_copy(deep=True)
    settings._gate = source.gate.model_copy(deep=True)
    settings._shadow = source.shadow.model_copy(deep=True)
    settings.knowledge_base_path = run_dir / query_id / "knowledge.sqlite"
    settings.log_file = run_dir / query_id / "worker.log"
    return settings


def rows_hash(rows: list) -> str:
    return hashlib.sha256(
        json.dumps(rows, default=str, separators=(",", ":")).encode()
    ).hexdigest()


def sealed_event(payload: dict) -> dict:
    """Freeze an event in its exact wire form before it is shared or retained."""
    return json.loads(json.dumps(payload, default=str, allow_nan=False))


def log_event(events: list, payload: dict, path: Path) -> dict:
    """Append an immutable event and durably rewrite the sidecar with it."""
    event = sealed_event({
        **payload, "seq": len(events) + 1, "monotonic_ns": time.monotonic_ns(),
    })
    events.append(event)
    checkpoint(path, {"events": events})
    return event


def check_reference(rows: int, checksum: str, reference: tuple) -> None:
    if not checksum or (rows, checksum) != reference:
        raise IntegrityStop("Exact fetched row count/hash differs from primary reference")


async def primary_sample(runtime, sql, pattern, sample_id, emit, reference=None):
    started = time.perf_counter_ns()
    emit({"kind": "primary_start", "sample_id": sample_id})
    try:
        rows, _, observation = await runtime.execute_rows(sql, pattern)
        checksum = rows_hash(rows)
        if reference is not None:
            check_reference(len(rows), checksum, reference)
        sample = {
            "protocol_version": VERSION, "sample_id": sample_id, "status": "ok",
            "query_ms": observation["latency_ms"], "rows": len(rows),
            "result_hash": checksum, "policy_id": observation.get("policy_id"),
            "rolled_back": observation.get("rolled_back", False),
        }
    except psycopg.errors.QueryCanceled as exc:
        sample = {"protocol_version": VERSION, "sample_id": sample_id,
                  "status": "statement_timeout", "error_type": type(exc).__name__,
                  "sqlstate": exc.sqlstate}
    sample["wall_ms"] = (time.perf_counter_ns() - started) / 1_000_000
    emit({"kind": "primary_end", "sample_id": sample_id, "sample": sample})
    return sample


def admit_sample(settings: Settings, sql: str, sample_id: str, emit=lambda _: None) -> dict:
    return asyncio.run(primary_sample(
        PromotionController(settings), sql, "admission", sample_id, emit
    ))


def observe_arms(executor, reference: tuple, emit) -> None:
    original = executor._run_query

    async def observed(*args, **kwargs):
        result = await original(*args, **kwargs)
        check_reference(result[1], result[2], reference)
        emit({"kind": "shadow_arm", "arm": "candidate" if args[1] else "native",
              "query_ms": result[0], "rows": result[1], "result_hash": result[2],
              "plan_hash": result[3], "commands": list(args[1]),
              "plans_available": False})
        return result
    executor._run_query = observed


async def run_opportunity(settings: Settings, fixture: dict, admission: list[dict], emit) -> dict:
    sql, query_id = fixture["sql"], fixture["query_id"]
    if len(admission) != 3 or any(s["status"] != "ok" for s in admission):
        raise ValueError("Exactly three complete fresh admission samples required")
    reference = admission[0]["rows"], admission[0]["result_hash"]
    for sample in admission:
        check_reference(sample["rows"], sample["result_hash"], reference)
    record = {
        "protocol_version": VERSION, "query_id": query_id, "status": "running",
        "gate": {}, "search": {"portfolio": [], "estimates": [], "validations": []},
        "evaluation": {"status": "not_applicable", "samples": []},
    }
    emit({"kind": "search_start"})
    controller = Orchestrator(settings)
    try:
        pattern = controller.register_query(sql)
        avg = mean(s["query_ms"] for s in admission)
        stats = QueryPatternStats(
            pattern_id=pattern, normalized_query=sql, query_text=sql,
            execution_count=3, avg_latency_ms=avg, p95_latency_ms=max(s["query_ms"] for s in admission),
            p99_latency_ms=max(s["query_ms"] for s in admission),
            total_cost_ms=sum(s["query_ms"] for s in admission), frequency_per_min=60.,
        )
        opportunities = await controller.opportunity_gate.evaluate(
            TelemetrySnapshot(pattern_stats=[stats])
        )
        record["gate"] = {"avg_latency_ms": avg, "frequency_per_min": 60.,
                          "admitted": bool(opportunities)}
        if not opportunities:
            record["status"] = "gate_skip"
            emit({"kind": "search_end", "record": record})
            return record
        opportunity = opportunities[0]
        record["gate"]["opportunity"] = opportunity.model_dump(mode="json")
        original_search = controller.hint_searcher.search

        async def search(opp):
            candidates = await original_search(opp)
            record["search"]["portfolio"] = [
                {"candidate_id": c.candidate_id, "description": c.description,
                 "commands": c.hint_set.to_local_set_commands()} for c in candidates
            ]
            emit({"kind": "portfolio", "record": record})
            return candidates
        controller.hint_searcher.search = search
        original_estimate = controller.cost_estimator.estimate

        async def estimate(opp, candidate):
            result = await original_estimate(opp, candidate)
            record["search"]["estimates"].append({
                "candidate_id": candidate.candidate_id, "description": candidate.description,
                "estimate": result.model_dump(mode="json"),
            })
            emit({"kind": "estimate", "record": record})
            return result
        controller.cost_estimator.estimate = estimate
        observe_arms(controller.shadow_executor, reference, emit)
        original_validate = controller.shadow_executor.validate

        async def validate(opp, candidate):
            emit({"kind": "validation_start", "candidate_id": candidate.candidate_id})
            result = await original_validate(opp, candidate)
            observed = None
            if result.status == ValidationStatus.PASSED:
                check_reference(result.baseline_rows, result.baseline_result_hash, reference)
                check_reference(result.shadow_rows, result.shadow_result_hash, reference)
                observed = {"native_ms": result.baseline_latency_ms,
                            "candidate_ms": result.shadow_latency_ms}
            record["search"]["validations"].append({
                "candidate_id": candidate.candidate_id, "description": candidate.description,
                "raw": result.model_dump(mode="json"), "observed": observed,
            })
            emit({"kind": "validation_end", "record": record})
            return result
        controller.shadow_executor.validate = validate
        original_check = controller.correctness_checker.check

        async def check(result):
            checked = await original_check(result)
            for validation in record["search"]["validations"]:
                if validation["raw"]["validation_id"] == result.validation_id:
                    validation["raw"] = result.model_dump(mode="json")
            emit({"kind": "correctness", "record": record})
            return checked
        controller.correctness_checker.check = check
        await controller._process_opportunity(opportunity)
        record["search"]["decision"] = json.loads(json.dumps(controller.last_decision))
        policies = controller.promotion_controller.active_policies
        record["search"]["policies"] = [p.model_dump(mode="json") for p in policies]
        if controller.last_decision.get("outcome") != "promoted":
            record["status"] = "rejected" if record["search"]["validations"] else "heuristic_skip"
            emit({"kind": "search_end", "record": record})
            return record
        record["status"] = "promoted"
        emit({"kind": "search_end", "record": record})
        emit({"kind": "evaluation_start"})
        selected_id = policies[0].policy_id
        native = PromotionController(settings)
        record["evaluation"]["status"] = "evaluable"
        for pair_index in range(3):
            order = ("native", "policy") if (42 + pair_index) % 2 == 0 else ("policy", "native")
            for branch in order:
                runtime = native if branch == "native" else controller.promotion_controller
                sample_id = f"{query_id}/heldout/{pair_index}/{branch}"
                sample = await primary_sample(runtime, sql, pattern, sample_id, emit, reference)
                sample.update(pair_index=pair_index, branch=branch, phase="evaluation")
                record["evaluation"]["samples"].append(sample)
                emit({"kind": "heldout", "record": record})
                if sample["status"] != "ok":
                    record["evaluation"]["status"] = "heldout_timeout"
                    break
                if branch == "policy" and (
                    sample["policy_id"] != selected_id or sample["rolled_back"]
                ):
                    record["evaluation"]["status"] = "policy_unavailable"
                    break
            if record["evaluation"]["status"] != "evaluable":
                break
        final_policy = policies[0].model_dump(mode="json")
        record["evaluation"]["final_policy"] = final_policy
        if (final_policy["status"] != "active"
                or not controller.promotion_controller.get_hints_for_pattern(pattern)):
            if record["evaluation"]["status"] == "evaluable":
                record["evaluation"]["status"] = "policy_unavailable"
        emit({"kind": "evaluation_end", "record": record})
        return record
    finally:
        controller.knowledge_base._conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    args = parser.parse_args()
    request = json.loads(args.request.read_text(encoding="utf-8"))
    validate_protocol(request["snapshot"]["protocol"])
    verify_source_snapshot(request["snapshot"]["runtime_sources"])
    verify_source_snapshot(request["snapshot"]["harness_sources"])
    if runtime_sources() != request["snapshot"]["runtime_sources"]:
        raise ValueError("Runtime source snapshot differs")
    query_id = request["query_id"]
    assets = Path(request["assets"])
    if f"{query_id}.sql" not in QUERY_NAMES:
        raise ValueError("Unapproved query")
    if digest(assets / "manifest.json") != EXPECTED["asset_manifest_sha256"]:
        raise ValueError("Fixture identity changed")
    query_path = assets / "queries" / f"{query_id}.sql"
    if digest(query_path) != request["snapshot"]["sql_hashes"][query_id]:
        raise ValueError("SQL hash changed")
    settings = isolated_settings(Path(request["run_dir"]), query_id)
    prefix = request["session_prefix"]
    if not prefix.startswith("mqjob_") or len(prefix.encode()) > 60:
        raise ValueError("Unsafe backend session prefix")
    os.environ["PGAPPNAME"] = prefix
    settings.log_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=settings.log_file, level=logging.INFO)
    events = []
    mode = request["mode"]
    phase = "admission" if mode == "admission" else "search"

    def emit(payload):
        nonlocal phase
        if payload["kind"] == "evaluation_start":
            phase = "evaluation"
        event = log_event(events, {
            "protocol_version": VERSION, "query_id": query_id, "phase": phase,
            **payload,
        }, args.request.parent / "sidecar.json")
        print(json.dumps(event, default=str, allow_nan=False), flush=True)
    try:
        query = query_path.read_text(encoding="utf-8")
        if mode == "admission":
            result = admit_sample(settings, query, request["sample_id"], emit)
        elif mode == "opportunity":
            result = asyncio.run(run_opportunity(
                settings, {"query_id": query_id, "sql": query,
                           "sql_sha256": digest(query_path)}, request["admission"], emit
            ))
        else:
            raise ValueError("Unknown worker mode")
        emit({"kind": "result", "result": result})
    except (IntegrityStop, Exception) as exc:
        emit({"kind": "fatal", "status": "integrity_stop" if isinstance(exc, IntegrityStop)
              else "worker_error", "error_type": type(exc).__name__,
              "sqlstate": getattr(exc, "sqlstate", None)})
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
