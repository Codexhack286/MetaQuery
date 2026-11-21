"""Real controller behavior with database execution replaced at its I/O boundary."""
import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest

from adaptivedb.controller.promotion_controller import PromotionController
from adaptivedb.validator.models import ValidationResult, ValidationStatus
from adaptivedb.validator.shadow_executor import ShadowExecutor
from experiments.job_bounded import worker as w


@pytest.fixture(autouse=True)
def no_database(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unit test attempted real DB connection")
    monkeypatch.setattr(psycopg.AsyncConnection, "connect", forbidden)


def admissions():
    return [{"sample_id": f"1a/admission/{i}", "status": "ok", "query_ms": 1000,
             "rows": 1, "result_hash": w.rows_hash([(1,)])} for i in range(3)]


def fixture():
    return {"query_id": "1a", "sql": "SELECT 1", "sql_sha256": "test"}


def test_settings_route_only_to_job_and_isolate_local_state(tmp_path):
    settings = w.isolated_settings(tmp_path, "1a")
    assert settings.postgres.db == "metaquery_job_primary_v1"
    assert settings.shadow_postgres.db == "metaquery_job_shadow_v1"
    assert settings.knowledge_base_path.is_relative_to(tmp_path)
    assert settings.knowledge_base_path != Path("data/knowledge_base.db")
    assert settings.controller.expected_repetitions == 20


def test_invalid_query_id_rejected_before_state_creation(tmp_path):
    with pytest.raises(ValueError):
        w.isolated_settings(tmp_path, "../escape")
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_actual_gate_uses_mean_query_time_and_skips_before_search(tmp_path):
    samples = admissions()
    for sample, latency in zip(samples, [100, 200, 300], strict=True):
        sample["query_ms"] = latency
        sample["wall_ms"] = 2000
    events = []
    result = await w.run_opportunity(w.isolated_settings(tmp_path, "1a"), fixture(),
                                     samples, events.append)
    assert result["status"] == "gate_skip"
    assert result["gate"]["avg_latency_ms"] == 200
    assert result["gate"]["frequency_per_min"] == 60
    assert not any(e["kind"] == "portfolio" for e in events)


def install_fake_io(monkeypatch, timeout=False, heldout_timeout=False, expire=False):
    validations = []
    reads = []

    async def validate(self, opportunity, candidate):
        validations.append(candidate.description)
        return ValidationResult(
            validation_id=str(len(validations)), opportunity_id=opportunity.opportunity_id,
            candidate_id=candidate.candidate_id,
            status=ValidationStatus.FAILED_TIMEOUT if timeout else ValidationStatus.PASSED,
            baseline_latency_ms=1000, shadow_latency_ms=800,
            baseline_rows=1, shadow_rows=1,
            baseline_result_hash=w.rows_hash([(1,)]), shadow_result_hash=w.rows_hash([(1,)]),
        )

    async def execute(self, sql, pattern, parameters=None):
        policies = self.active_policies
        reads.append("policy" if policies else "native")
        if heldout_timeout and policies:
            raise psycopg.errors.QueryCanceled("statement timeout")
        if policies and expire:
            policies[0].expires_at = datetime.now(UTC) - timedelta(seconds=1)
            self.get_hints_for_pattern(pattern)
        applied = policies[0].policy_id if policies and not expire else None
        return [(1,)], ["value"], {"latency_ms": 800 if applied else 1000,
                                  "policy_id": applied, "rolled_back": False}
    monkeypatch.setattr(ShadowExecutor, "validate", validate)
    monkeypatch.setattr(PromotionController, "execute_rows", execute)
    return validations, reads


@pytest.mark.asyncio
async def test_real_first_round_ranking_repetitions_and_fresh_pair_order(tmp_path, monkeypatch):
    validations, reads = install_fake_io(monkeypatch)
    events = []
    result = await w.run_opportunity(w.isolated_settings(tmp_path, "1a"), fixture(),
                                     admissions(), events.append)
    assert validations == ["join:hash-only"] * 3 + ["scan:index-only"] * 3 + ["agg:hash"] * 3
    assert reads == ["native", "policy", "policy", "native", "native", "policy"]
    assert result["status"] == "promoted"
    assert result["gate"]["opportunity"]["estimated_optimization_cost_ms"] == 100
    assert len(result["evaluation"]["samples"]) == 6
    assert len({s["sample_id"] for s in result["evaluation"]["samples"]}) == 6
    assert result["evaluation"]["status"] == "evaluable"
    assert [e["kind"] for e in events].count("portfolio") == 1


@pytest.mark.asyncio
async def test_whole_validator_timeout_is_rejection_not_block_failure(tmp_path, monkeypatch):
    validations, reads = install_fake_io(monkeypatch, timeout=True)
    result = await w.run_opportunity(w.isolated_settings(tmp_path, "1a"), fixture(),
                                     admissions(), lambda _: None)
    assert len(validations) == 9 and not reads
    assert result["status"] == "rejected"
    assert result["search"]["validations"][0]["observed"] is None


@pytest.mark.asyncio
async def test_heldout_timeout_keeps_promotion_and_stops_remaining_pairs(tmp_path, monkeypatch):
    _, reads = install_fake_io(monkeypatch, heldout_timeout=True)
    result = await w.run_opportunity(w.isolated_settings(tmp_path, "1a"), fixture(),
                                     admissions(), lambda _: None)
    assert result["status"] == "promoted"
    assert result["search"]["decision"]["outcome"] == "promoted"
    assert result["evaluation"]["status"] == "heldout_timeout"
    assert reads == ["native", "policy"]


@pytest.mark.asyncio
async def test_expired_policy_never_has_evaluable_fixed_policy_savings(tmp_path, monkeypatch):
    install_fake_io(monkeypatch, expire=True)
    result = await w.run_opportunity(w.isolated_settings(tmp_path, "1a"), fixture(),
                                     admissions(), lambda _: None)
    assert result["status"] == "promoted"
    assert result["evaluation"]["status"] == "policy_unavailable"


def test_sidecar_rewrites_cannot_retroactively_change_earlier_events(tmp_path):
    events = []
    record = {"status": "running", "validations": []}
    w.log_event(events, {"kind": "portfolio", "record": record},
                tmp_path / "sidecar.json")
    record["status"] = "rejected"
    record["validations"].append("late")
    w.log_event(events, {"kind": "result", "record": record},
                tmp_path / "sidecar.json")
    saved = json.loads((tmp_path / "sidecar.json").read_text(encoding="utf-8"))["events"]
    assert saved[0]["record"] == {"status": "running", "validations": []}
    assert saved[1]["record"]["status"] == "rejected"
    assert [event["seq"] for event in saved] == [1, 2]
    assert saved == events


@pytest.mark.asyncio
async def test_wall_duration_uses_high_resolution_clock(monkeypatch):
    class Runtime:
        async def execute_rows(self, *args, **kwargs):
            return [(1,)], ["value"], {"latency_ms": .5, "policy_id": None,
                                       "rolled_back": False}

    ticks = iter([1_000_000, 5_000_000])
    monkeypatch.setattr(w.time, "perf_counter_ns", lambda: next(ticks))
    monkeypatch.setattr(w.time, "monotonic_ns", lambda: 0)
    sample = await w.primary_sample(Runtime(), "SELECT 1", "admission",
                                    "1a/admission/0", lambda _: None)
    assert sample["status"] == "ok"
    assert sample["wall_ms"] == 4.0


@pytest.mark.asyncio
async def test_partial_arm_observer_preserves_returns_and_stops_on_mismatch():
    class Executor:
        async def _run_query(self, *args, **kwargs):
            return returned

    returned = (10., 1, w.rows_hash([(1,)]), "plan")
    executor = Executor()
    events = []
    w.observe_arms(executor, (1, w.rows_hash([(1,)])), events.append)
    assert await executor._run_query("SELECT 1", [], connection=object()) is returned
    assert events[0]["kind"] == "shadow_arm"
    returned = (10., 1, w.rows_hash([(2,)]), "plan")
    with pytest.raises(w.IntegrityStop):
        await executor._run_query("SELECT 2", [])
    assert not issubclass(w.IntegrityStop, Exception)


@pytest.mark.asyncio
async def test_observer_does_not_swallow_cancellation():
    class Executor:
        async def _run_query(self, *args, **kwargs):
            raise asyncio.CancelledError
    executor = Executor()
    w.observe_arms(executor, (1, "hash"), lambda _: None)
    with pytest.raises(asyncio.CancelledError):
        await executor._run_query("SELECT 1", [])
