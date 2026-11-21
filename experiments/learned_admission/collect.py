"""Paid native probes and two-arm submitted replay. No model training here."""
import argparse
import hashlib
import json
import random
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

import psycopg

from adaptivedb.candidate_search.models import HintSet
from adaptivedb.config import get_settings
from experiments.validation_budget.measurement import execute_fresh, measure_pair
from experiments.validation_budget.models import ExperimentConfig
from experiments.validation_budget.runner import _fixtures, _git, _metadata, _write, optimize

from .dataset import admission_features, group_registry, pilot_readiness, walk


class DeadlineExceeded(TimeoutError):
    """A declared collection envelope expired; preserve partial observations."""


class BlockDeadline:
    def __init__(self, seconds, clock=perf_counter):
        self.clock = clock
        self.started = clock()
        self.limit = seconds

    @property
    def elapsed_seconds(self):
        return self.clock() - self.started

    def check(self):
        if self.elapsed_seconds >= self.limit:
            raise DeadlineExceeded("declared block soft deadline exceeded")


def default_protocol(version="legacy-v1"):
    names = {"legacy-v1": "protocol.json", "ordered-analytics-v2": "protocol-v2.json"}
    if version not in names:
        raise ValueError("unknown Plan D protocol version")
    return json.loads(Path(__file__).with_name(names[version]).read_text(encoding="utf-8"))


def validate_protocol(protocol):
    normalized = dict(protocol)
    if normalized.get("purpose") == "smoke":
        if normalized.get("fresh_repetitions") != 2:
            raise ValueError("smoke has exactly two fresh executions")
        normalized.update(purpose="evaluation", fresh_repetitions=500)
    if normalized != default_protocol(normalized.get("protocol_version", "legacy-v1")):
        raise ValueError("protocol differs from frozen Plan D configuration")


def route_candidates(plan: dict) -> dict[str, HintSet]:
    if any("Join" in n.get("Node Type", "") or n.get("Node Type") == "Nested Loop"
           for n in walk(plan)):
        return {
            "join:hash-only": HintSet(enable_hashjoin=True, enable_mergejoin=False, enable_nestloop=False),
            "join:nestloop-only": HintSet(enable_hashjoin=False, enable_mergejoin=False, enable_nestloop=True),
        }
    return {"parallel:workers-4": HintSet(max_parallel_workers_per_gather=4),
            "parallel:setup-cost-100": HintSet(parallel_setup_cost=100.)}


def probe_native(conn, sql: str, deadline=None, checkpoint=None, prefix="probe") -> dict:
    deadline = deadline or BlockDeadline(1800)
    started, persistence = perf_counter(), 0.
    probe = {"status": "running", "samples": [], "cost_ms": 0.,
             "acquired_at": datetime.now(UTC).isoformat()}

    def save():
        nonlocal persistence
        probe["cost_ms"] = (perf_counter() - started - persistence) * 1000
        tick = perf_counter()
        if checkpoint:
            checkpoint(probe)
        persistence += perf_counter() - tick

    try:
        for index in range(3):
            deadline.check()
            sample = execute_fresh(conn, sql, None)
            sample["sample_id"] = f"{prefix}/native/{index}"
            probe["samples"].append(sample)
            save()
            deadline.check()
            if sample["status"] != "ok":
                raise ValueError(f"native probe failed: {sample['error']}")
        if len({(s["rows"], s["result_hash"]) for s in probe["samples"]}) != 1:
            raise ValueError("unstable native probe results")
        deadline.check()
        with conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SET LOCAL statement_timeout = '30s'")
            probe["plan"] = conn.execute(f"EXPLAIN (FORMAT JSON) {sql}").fetchone()[0][0]["Plan"]
        probe["plan_sample_id"] = f"{prefix}/plan"
        probe["features_H100"] = admission_features(probe, 100)
        deadline.check()
        probe["status"] = "complete"
        return probe
    except BaseException as exc:
        probe.update(status="incomplete", error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        save()


def _tag_decision(state, prefix):
    for name, samples in state.get("discovery", {}).items():
        for i, sample in enumerate(samples):
            sample["sample_id"] = f"{prefix}/discovery/{name}/{i}"
    for i, sample in enumerate(state.get("confirmation", [])):
        sample["sample_id"] = f"{prefix}/confirmation/{state['shortlisted']}/{i}"


def collect_opportunity(primary, shadow, fixture, group, protocol, seed, deadline, checkpoint):
    started = perf_counter()
    prefix = f"{seed}/{fixture['query_id']}"
    record = {"query_id": fixture["query_id"], **group, "seed": seed, "status": "running",
              "probe": {}, "decision": {}, "execution": {"native": [], "action": []}}

    def save():
        record["wall_ms"] = (perf_counter() - started) * 1000
        checkpoint(record)

    def probe_checkpoint(probe):
        record["probe"] = probe
        save()

    try:
        record["probe"] = probe_native(primary, fixture["sql"], deadline=deadline,
                                      checkpoint=probe_checkpoint, prefix=f"{prefix}/probe")
        setup_started = perf_counter()
        candidates = route_candidates(record["probe"]["plan"])
        # Same seeded two-arm order for the only search action; no gate sees outcomes.
        names = list(candidates)
        random.Random(seed).shuffle(names)
        candidates = {n: candidates[n] for n in names}
        record["candidate_commands"] = {n: h.to_local_set_commands() for n, h in candidates.items()}
        reference = (record["probe"]["samples"][0]["rows"],
                     record["probe"]["samples"][0]["result_hash"])
        integrity_failure = []

        def measure(name, index, phase):
            if integrity_failure:
                raise ValueError(f"stop after invalid search evidence: {integrity_failure[0]}")
            deadline.check()
            result = measure_pair(shadow, fixture["sql"], candidates[name],
                                  bool((seed + index + (phase == "confirmation")) % 2))
            # Primary/shadow fixture parity is necessary, not just shadow self-parity.
            if result.correct and (result.native_rows, result.native_hash) != reference:
                result.status = "mismatch"
                result.error = "primary admission probe differs from native shadow results"
            if not result.correct:
                integrity_failure.append(result.error or result.status)
            return result

        def decision_checkpoint(state):
            _tag_decision(state, prefix)
            record["decision"] = {**state, "setup_ms": setup_ms,
                                  "optimization_wall_ms": state["optimization_wall_ms"] + setup_ms}
            save()

        config = ExperimentConfig(discovery_budget_ms=protocol["discovery_budget_ms"],
                                  reference_horizon=protocol["reference_horizon"])
        setup_ms = (perf_counter() - setup_started) * 1000
        config.discovery_budget_ms = max(.000001, protocol["discovery_budget_ms"] - setup_ms)
        if setup_ms >= protocol["discovery_budget_ms"]:
            decision = {"selected": None, "shortlisted": None, "discovery": {},
                        "confirmation": [], "optimization_wall_ms": 0.,
                        "decision": {"accepted": False, "reasons": ["setup_budget_exhausted"]}}
        else:
            decision = optimize("fixed3", candidates, config, measure, None, decision_checkpoint)
        decision_checkpoint(decision)
        if record["decision"]["selected"] is not None:
            projected = record["decision"]["decision"]["saving_ms"] * protocol["reference_horizon"]
            if projected <= record["decision"]["optimization_wall_ms"]:
                record["decision"]["selected"] = None
                record["decision"]["decision"]["accepted"] = False
                record["decision"]["decision"]["reasons"].append("setup_cost_nonpositive_net")
        deadline.check()
        observations = [s for samples in record["decision"]["discovery"].values() for s in samples]
        observations += record["decision"]["confirmation"]
        if any(not s["correct"] for s in observations):
            raise ValueError("invalid search evidence; do not train from this opportunity")
        for index in range(protocol["fresh_repetitions"]):
            order = ("native", "action") if (seed + index) % 2 else ("action", "native")
            for branch in order:
                deadline.check()
                tick = perf_counter()
                selected = record["decision"]["selected"] if branch == "action" else None
                sample = execute_fresh(primary, fixture["sql"], candidates[selected] if selected else None)
                sample["wall_ms"] = (perf_counter() - tick) * 1000
                sample["sample_id"] = f"{prefix}/fresh/{branch}/{index}"
                sample["correct"] = (sample["status"] == "ok" and bool(sample["result_hash"])
                                     and (sample["rows"], sample["result_hash"]) == reference)
                record["execution"][branch].append(sample)
                if not sample["correct"]:
                    raise ValueError("invalid fresh execution evidence")
                deadline.check()
            if (index + 1) % 50 == 0:
                save()
        record["status"] = "complete"
        return record
    except BaseException as exc:
        record.update(status="incomplete", error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        save()
        if record["status"] == "complete":
            try:
                deadline.check()
            except DeadlineExceeded as exc:
                record.update(status="incomplete", error=str(exc))
                save()
                raise


def _source_hashes():
    paths = sorted(Path("experiments/learned_admission").glob("*.*"))
    paths += sorted(Path("experiments/validation_budget").glob("*.py"))
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file()}


def _require_pilot(output, seed, protocol):
    if seed == 42:
        return
    pilot = output.parent / "run-42"
    try:
        manifest = json.loads((pilot / "manifest.json").read_text(encoding="utf-8"))
        data = json.loads((pilot / "results.json").read_text(encoding="utf-8"))
        if manifest.get("seed") != 42 or data.get("purpose") != "evaluation":
            raise ValueError("pilot block identity/purpose invalid")
        fixtures = _fixtures(protocol["fixture_paths"])
        groups = group_registry(fixtures)
        if manifest.get("fixtures") != fixtures or manifest.get("groups") != groups:
            raise ValueError("pilot fixture contents or registry changed")
        if (data["status"] != "complete" or manifest["protocol"] != protocol
                or manifest["sources"] != _source_hashes() or protocol["purpose"] != "evaluation"
                or not pilot_readiness(data["queries"], registry=groups)["ready"]):
            raise ValueError("pilot did not pass under the current unchanged protocol/source")
        if seed == 44:
            previous_root = output.parent / "run-43"
            previous = json.loads((previous_root / "results.json").read_text(encoding="utf-8"))
            prior_manifest = json.loads((previous_root / "manifest.json").read_text(encoding="utf-8"))
            if (previous["status"] != "complete" or previous.get("purpose") != "evaluation"
                    or prior_manifest.get("seed") != 43 or prior_manifest.get("protocol") != protocol
                    or prior_manifest.get("sources") != _source_hashes()
                    or prior_manifest.get("fixtures") != fixtures
                    or prior_manifest.get("groups") != groups
                    or set(r["query_id"] for r in previous["queries"]) != set(groups)
                    or len(previous["queries"]) != len(groups)):
                raise ValueError("pilot replication block 43 incomplete")
    except (OSError, KeyError) as exc:
        raise ValueError("passed pilot required before replication") from exc


def collect_block(output: Path, seed: int, protocol: dict) -> Path:
    validate_protocol(protocol)
    if seed not in (42, 43, 44):
        raise ValueError("only declared process seeds 42,43,44 are permitted")
    if protocol["purpose"] == "evaluation" and output.name != f"run-{seed}":
        raise ValueError("use canonical run-<seed> output name within a study root")
    _require_pilot(output, seed, protocol)
    output.mkdir(parents=True, exist_ok=False)
    deadline = BlockDeadline(protocol["block_limit_seconds"])
    data = {"status": "initializing", "purpose": protocol["purpose"], "queries": []}
    try:
        fixtures = _fixtures(protocol["fixture_paths"])
        groups = group_registry(fixtures)
        if protocol["purpose"] == "smoke":
            fixtures = [{"query_id": "smoke_select1", "sql": "SELECT 1"}]
            groups = {"smoke_select1": {"template_group": "smoke", "generator_family": "smoke"}}
        settings = get_settings()
        with (psycopg.connect(settings.postgres.dsn, autocommit=True, connect_timeout=5) as primary,
              psycopg.connect(settings.shadow_postgres.dsn, autocommit=True, connect_timeout=5) as shadow):
            manifest = {
                "created": datetime.now(UTC).isoformat(), "seed": seed, "protocol": protocol,
                "protocol_sha256": hashlib.sha256(json.dumps(protocol, sort_keys=True).encode()).hexdigest(),
                "sources": _source_hashes(),
                "git_head": _git("rev-parse", "HEAD"), "git_status": _git("status", "--short"),
                "dirty_diff_sha256": hashlib.sha256(_git("diff", "HEAD").encode()).hexdigest(),
                "fixtures": fixtures, "groups": groups,
                "primary": _metadata(primary), "shadow": _metadata(shadow),
                "boundary": "paid probes separate from search; shared connections/metadata and checkpoint persistence excluded; raw wall deadline includes all harness time",
            }
            _write(output / "manifest.json", manifest)
            data["status"] = "running"
            for fixture in fixtures:
                deadline.check()
                current = {}
                data["queries"].append(current)

                def checkpoint(record, current=current):
                    current.clear()
                    current.update(record)
                    _write(output / "results.json", data)

                collect_opportunity(primary, shadow, fixture, groups[fixture["query_id"]],
                                    protocol, seed, deadline, checkpoint)
                print(f"{fixture['query_id']}: selected={current['decision']['selected']} "
                      f"search={current['decision']['optimization_wall_ms']:.1f}ms "
                      f"probe={current['probe']['cost_ms']:.1f}ms "
                      f"fresh={len(current['execution']['native'])}/branch", flush=True)
            data["status"] = "complete"
            if protocol["purpose"] == "evaluation":
                data["readiness"] = pilot_readiness(data["queries"], registry=groups)
                _write(output / "readiness.json", data["readiness"])
            print(json.dumps(data.get("readiness", {"smoke": True})), flush=True)
    except BaseException as exc:
        data.update(status="incomplete", error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        data["block_elapsed_seconds"] = deadline.elapsed_seconds
        if data["block_elapsed_seconds"] >= deadline.limit:
            data.update(status="incomplete", error="block deadline exceeded during final persistence")
        _write(output / "results.json", data)
        if deadline.elapsed_seconds >= deadline.limit:
            data.update(status="incomplete", error="block deadline exceeded during final persistence")
            _write(output / "results.json", data)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    protocol = json.loads(args.protocol.read_text(encoding="utf-8"))
    if args.smoke:
        protocol.update(purpose="smoke", fresh_repetitions=2)
    print(collect_block(args.output, args.seed, protocol))


if __name__ == "__main__":
    main()
