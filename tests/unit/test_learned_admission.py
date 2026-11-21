"""Opportunity-level admission evidence, with no database dependency."""
import copy

import pytest


def record(query_id="scan_rare", selected=True):
    from experiments.validation_budget.models import PairSample

    family = ("scan-selectivity" if query_id.startswith("scan_") else
              "join-crossover" if query_id.startswith("join_") else "AdaptiveShop")
    group = family if family != "AdaptiveShop" else f"shop/{query_id}"
    prefix = f"42/{query_id}"
    selected = ("join:hash-only" if family == "join-crossover" else "parallel:workers-4") if selected else None
    evidence = PairSample(native_ms=100., candidate_ms=50., pair_wall_ms=1.,
                          native_rows=1, candidate_rows=1, native_hash="x", candidate_hash="x").to_dict()
    return {
        "query_id": query_id, "seed": 42, "sql_sha256": "a" * 64, "template_group": group,
        "generator_family": family, "status": "complete",
        "probe": {"status": "complete", "cost_ms": 30., "samples": [
            {"query_ms": 10., "rows": 1, "result_hash": "x", "status": "ok",
             "sample_id": f"{prefix}/probe/native/{i}"} for i in range(3)],
            "plan_sample_id": f"{prefix}/probe/plan",
            "plan": {"Node Type": "Seq Scan", "Total Cost": 100., "Plan Rows": 10}},
        "decision": {"selected": selected, "shortlisted": selected, "optimization_wall_ms": 200.,
                     "decision": {"accepted": bool(selected)}, "discovery": {
                         selected: [{**evidence, "sample_id": f"{prefix}/discovery/{selected}/{i}"}
                                    for i in range(3)]} if selected else {},
                     "confirmation": [{**evidence, "sample_id": f"{prefix}/confirmation/{selected}/{i}"}
                                      for i in range(10)] if selected else []},
        "execution": {branch: [
            {"wall_ms": ms, "correct": True, "status": "ok", "rows": 1, "result_hash": "x",
             "sample_id": f"{prefix}/fresh/{branch}/{i}"} for i in range(500)]
            for branch, ms in (("native", 10.), ("action", 6.))},
    }


def test_paid_probe_charged_once_on_each_policy_path():
    from experiments.learned_admission.dataset import opportunity_rows, policy_net_ms

    row = next(r for r in opportunity_rows(record()) if r["horizon"] == 100)
    assert row["incremental_action_net_ms"] == 200.
    assert row["y_profitable_search"]
    assert policy_net_ms(True, 200., 30.) == 170.
    assert policy_net_ms(False, 200., 30.) == -30.
    assert policy_net_ms(True, 200., 30., 5.) == 165.


def test_noisy_rejected_action_cannot_create_positive_label():
    from experiments.learned_admission.dataset import opportunity_rows

    rejected = record(selected=None)
    rejected["decision"]["optimization_wall_ms"] = 1.
    for sample in rejected["execution"]["action"]:
        sample["wall_ms"] = 9.8
    row = next(r for r in opportunity_rows(rejected) if r["horizon"] == 100)
    assert row["incremental_action_net_ms"] == pytest.approx(19.)
    assert not row["y_profitable_search"]


def test_readiness_counts_groups_not_replicas_or_horizons():
    from experiments.learned_admission.dataset import pilot_readiness

    ids = ["scan_rare", "scan_medium", "scan_common", "join_selective", "join_broad",
           "revenue_by_category", "top_products", "customer_spending", "sales_trend",
           "inventory_turnover", "review_avg"]
    records = [record(q, q in ("scan_rare", "scan_medium")) for q in ids]
    for r in records:
        if not r["decision"]["selected"]:
            for s in r["execution"]["action"]:
                s["wall_ms"] = 10.
    result = pilot_readiness(records)
    assert result["positive_groups"] == ["scan-selectivity"]
    assert "join-crossover" in result["negative_groups"]
    assert not result["ready"]
    records[3] = record("join_selective")
    assert pilot_readiness(records)["ready"]


def test_admission_features_are_prevalidation_only():
    from experiments.learned_admission.dataset import admission_features

    probe = record()["probe"]
    features = admission_features(probe, 100)
    assert features == {"native_median_ms": 10., "horizon": 100., "est_cost": 100.,
                        "est_rows": 10., "num_joins": 0., "num_sorts": 0.,
                        "num_aggs": 0., "parallel": 0.}
    assert admission_features({**probe, "correct_int": 0, "candidate_ms": 999,
                               "query_id": "leak", "seed": 42}, 100) == features
    bad = copy.deepcopy(probe)
    bad["plan"]["Total Cost"] = float("nan")
    with pytest.raises(ValueError):
        admission_features(bad, 100)


@pytest.mark.parametrize("problem", ["cost", "prefix", "failed"])
def test_missing_cost_or_incomplete_or_failed_stream_is_not_trainable(problem):
    from experiments.learned_admission.dataset import opportunity_rows

    data = record()
    if problem == "cost":
        del data["probe"]["cost_ms"]
    elif problem == "prefix":
        data["execution"]["action"] = data["execution"]["action"][:99]
    else:
        data["execution"]["action"][0] = {"wall_ms": 0., "correct": False}
    with pytest.raises(ValueError):
        opportunity_rows(data)


def test_group_registry_requires_exact_registered_fixtures():
    from experiments.learned_admission.dataset import group_registry

    fixtures = [{"query_id": name, "sql": "SELECT " + str(i)} for i, name in enumerate([
        "scan_rare", "scan_medium", "scan_common", "join_selective", "join_broad",
        "revenue_by_category", "top_products", "customer_spending", "sales_trend",
        "inventory_turnover", "review_avg"])]
    registry = group_registry(fixtures)
    assert registry["scan_rare"]["template_group"] == registry["scan_common"]["template_group"]
    assert registry["join_selective"]["template_group"] == registry["join_broad"]["template_group"]
    assert len({r["template_group"] for r in registry.values()}) == 8
    with pytest.raises(ValueError):
        group_registry(fixtures + [fixtures[0]])
    with pytest.raises(ValueError):
        group_registry([{"query_id": "unexpected", "sql": "SELECT 1"}])


def test_routing_uses_plan_not_query_identity():
    from experiments.learned_admission.collect import route_candidates

    joins = route_candidates({"Node Type": "Aggregate", "Plans": [{"Node Type": "Nested Loop"}]})
    assert list(joins) == ["join:hash-only", "join:nestloop-only"]
    assert joins["join:hash-only"].enable_nestloop is False
    scans = route_candidates({"Node Type": "Seq Scan"})
    assert list(scans) == ["parallel:workers-4", "parallel:setup-cost-100"]
    assert scans["parallel:workers-4"].parallel_setup_cost is None


def test_deadline_preserves_last_step_overrun_without_extending_limit():
    from experiments.learned_admission.collect import BlockDeadline, DeadlineExceeded

    clock = [0.]
    deadline = BlockDeadline(1800, clock=lambda: clock[0])
    clock[0] = 1799
    deadline.check()
    clock[0] = 1801
    with pytest.raises(DeadlineExceeded):
        deadline.check()
    assert deadline.elapsed_seconds == 1801


def test_protocol_cannot_silently_change_frozen_rules():
    from experiments.learned_admission.collect import validate_protocol

    with pytest.raises(ValueError):
        validate_protocol({"discovery_budget_ms": 4000})


def test_collection_separates_paid_probes_action_and_fresh_streams(monkeypatch):
    from experiments.learned_admission import collect
    from experiments.validation_budget.models import PairSample

    events, checkpoints = [], []
    probe = record()["probe"]
    probe.update(status="complete")

    def fake_probe(conn, sql, **kwargs):
        events.append("probe")
        return probe

    def fake_pair(*args, **kwargs):
        events.append("pair")
        return PairSample(native_ms=100, candidate_ms=50, pair_wall_ms=1,
                          native_rows=1, candidate_rows=1, native_hash="x", candidate_hash="x")

    def fake_fresh(*args, **kwargs):
        events.append("fresh")
        return {"status": "ok", "wall_ms": 1., "query_ms": .5,
                "rows": 1, "result_hash": "x"}

    monkeypatch.setattr(collect, "probe_native", fake_probe)
    monkeypatch.setattr(collect, "measure_pair", fake_pair)
    monkeypatch.setattr(collect, "execute_fresh", fake_fresh)
    result = collect.collect_opportunity(
        None, None, {"query_id": "q", "sql": "SELECT 1"},
        {"template_group": "g", "generator_family": "f"},
        collect.default_protocol(), 42, collect.BlockDeadline(1800),
        lambda state: checkpoints.append(copy.deepcopy(state)))
    assert result["status"] == "complete"
    assert events[0] == "probe"
    assert events.count("pair") == 16
    assert events.count("fresh") == 1000
    assert len(result["execution"]["native"]) == len(result["execution"]["action"]) == 500
    ids = [s["sample_id"] for values in result["execution"].values() for s in values]
    ids += [s["sample_id"] for values in result["decision"]["discovery"].values() for s in values]
    ids += [s["sample_id"] for s in result["decision"]["confirmation"]]
    assert len(ids) == len(set(ids))
    assert len(checkpoints) > 1


def test_aborted_opportunity_preserves_partial_fresh_work(monkeypatch):
    from experiments.learned_admission import collect
    from experiments.validation_budget.models import PairSample

    checkpoints = []
    probe = record()["probe"]
    probe.update(status="complete")
    monkeypatch.setattr(collect, "probe_native", lambda *a, **k: probe)
    monkeypatch.setattr(collect, "measure_pair", lambda *a, **k: PairSample(
        native_ms=1, candidate_ms=1, native_hash="x", candidate_hash="x",
        native_rows=1, candidate_rows=1))
    calls = []

    def failing_fresh(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt()
        return {"status": "ok", "wall_ms": 1., "rows": 1, "result_hash": "x"}

    monkeypatch.setattr(collect, "execute_fresh", failing_fresh)
    with pytest.raises(KeyboardInterrupt):
        collect.collect_opportunity(None, None, {"query_id": "q", "sql": "SELECT 1"},
            {"template_group": "g", "generator_family": "f"}, collect.default_protocol(),
            42, collect.BlockDeadline(1800),
            lambda state: checkpoints.append(copy.deepcopy(state)))
    assert checkpoints[-1]["status"] == "incomplete"
    assert sum(len(s) for s in checkpoints[-1]["execution"].values()) == 1
    assert checkpoints[-1]["wall_ms"] > 0


def test_action_setup_cost_is_charged_and_can_reverse_acceptance(monkeypatch):
    from experiments.learned_admission import collect
    from experiments.validation_budget import runner
    from experiments.validation_budget.models import PairSample

    clock = [0.]
    monkeypatch.setattr(collect, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(runner, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(collect, "probe_native", lambda *a, **k: record()["probe"])
    original_route = collect.route_candidates

    def costly_route(plan):
        clock[0] += .1
        return original_route(plan)

    monkeypatch.setattr(collect, "route_candidates", costly_route)
    monkeypatch.setattr(collect, "measure_pair", lambda *a, **k: PairSample(
        native_ms=1., candidate_ms=.5, native_hash="x", candidate_hash="x",
        native_rows=1, candidate_rows=1))
    monkeypatch.setattr(collect, "execute_fresh", lambda *a, **k: {
        "status": "ok", "wall_ms": 1., "rows": 1, "result_hash": "x"})
    result = collect.collect_opportunity(None, None, {"query_id": "q", "sql": "SELECT 1"},
        {"template_group": "g", "generator_family": "f"}, collect.default_protocol(), 42,
        collect.BlockDeadline(1800, clock=lambda: clock[0]), lambda state: None)
    assert result["decision"]["optimization_wall_ms"] >= 100.
    assert result["decision"]["selected"] is None


def test_replication_cannot_start_without_a_passed_pilot(tmp_path, monkeypatch):
    from experiments.learned_admission import collect

    def no_database():
        raise AssertionError("database opened before pilot guard")

    monkeypatch.setattr(collect, "get_settings", no_database)
    with pytest.raises(ValueError, match="pilot"):
        collect.collect_block(tmp_path / "run-43", 43, collect.default_protocol())


def test_readiness_rejects_fabricated_four_record_inventory():
    from experiments.learned_admission.dataset import pilot_readiness

    records = [record("scan_rare"), record("join_selective"),
               record("revenue_by_category", None), record("top_products", None)]
    for r in records[2:]:
        for s in r["execution"]["action"]:
            s["wall_ms"] = 10.
    assert not pilot_readiness(records)["ready"]


def test_selected_name_without_confirmation_is_not_accepted_evidence():
    from experiments.learned_admission.dataset import opportunity_rows

    unsupported = record()
    del unsupported["decision"]["confirmation"]
    with pytest.raises(ValueError, match="confirmation"):
        opportunity_rows(unsupported)


def test_search_integrity_failure_stops_before_another_pair(monkeypatch):
    from experiments.learned_admission import collect
    from experiments.validation_budget.models import PairSample

    checkpoints, calls = [], []
    monkeypatch.setattr(collect, "probe_native", lambda *a, **k: record()["probe"])

    def bad_pair(*args, **kwargs):
        calls.append(1)
        return PairSample(native_hash="native", candidate_hash="wrong", status="mismatch",
                          pair_wall_ms=5)

    monkeypatch.setattr(collect, "measure_pair", bad_pair)
    with pytest.raises(ValueError):
        collect.collect_opportunity(None, None, {"query_id": "q", "sql": "SELECT 1"},
            {"template_group": "g", "generator_family": "f"}, collect.default_protocol(), 42,
            collect.BlockDeadline(1800), lambda r: checkpoints.append(copy.deepcopy(r)))
    assert len(calls) == 1
    assert sum(len(s) for s in checkpoints[-1]["decision"]["discovery"].values()) == 1
    assert checkpoints[-1]["decision"]["optimization_wall_ms"] > 0


def test_block_identity_and_fixture_guard(tmp_path, monkeypatch):
    import json

    from experiments.learned_admission import collect

    pilot = tmp_path / "run-42"
    pilot.mkdir()
    protocol = collect.default_protocol()
    groups = {"q": {"sql_sha256": "old"}}
    manifest = {"seed": 999, "protocol": protocol, "sources": collect._source_hashes(),
                "fixtures": [{"query_id": "q", "sql": "SELECT 1"}], "groups": groups}
    (pilot / "manifest.json").write_text(json.dumps(manifest))
    (pilot / "results.json").write_text(json.dumps({
        "status": "complete", "purpose": "evaluation", "queries": []}))
    monkeypatch.setattr(collect, "pilot_readiness", lambda records, **k: {"ready": True})
    with pytest.raises(ValueError, match="identity"):
        collect._require_pilot(tmp_path / "run-43", 43, protocol)
    manifest["seed"] = 42
    (pilot / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="fixture"):
        collect._require_pilot(tmp_path / "run-43", 43, protocol)


def test_observation_overlap_cannot_be_used_for_readiness():
    from experiments.learned_admission.dataset import opportunity_rows

    data = record()
    data["execution"]["action"][0]["sample_id"] = data["probe"]["samples"][0]["sample_id"]
    with pytest.raises(ValueError, match="identities"):
        opportunity_rows(data)


def test_registered_group_cannot_be_invented():
    from experiments.learned_admission.dataset import opportunity_rows

    data = record()
    data["template_group"] = "invented"
    with pytest.raises(ValueError, match="correspondence"):
        opportunity_rows(data)
