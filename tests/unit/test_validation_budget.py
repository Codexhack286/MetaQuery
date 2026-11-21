"""Full-cost experimental validation, independent of PostgreSQL."""
import pytest


def test_full_cost_and_short_prefixes():
    from experiments.validation_budget.models import realized_net_ms

    assert realized_net_ms([20.] * 10, [10.] * 10, 100., 5) == -50.
    assert realized_net_ms([20.] * 10, [10.] * 10, 100., 10) == 0.
    with pytest.raises(ValueError):
        realized_net_ms([20.], [10.], 0., 2)
    with pytest.raises(ValueError):
        realized_net_ms([20.], [10.], -1., 1)


def test_pair_correctness_requires_nonempty_hashes_exact_rows_and_success():
    from experiments.validation_budget.models import PairSample

    assert PairSample(native_rows=1, candidate_rows=1, native_hash="a", candidate_hash="a").correct
    assert not PairSample(native_rows=1, candidate_rows=2, native_hash="a", candidate_hash="a").correct
    assert not PairSample().correct
    assert not PairSample(native_rows=1, candidate_rows=1, native_hash="a",
                          candidate_hash="a", status="timeout", pair_wall_ms=30).correct


def test_config_rejects_invalid_experiment():
    from experiments.validation_budget.models import ExperimentConfig

    with pytest.raises(ValueError):
        ExperimentConfig(horizons=[0])
    with pytest.raises(ValueError):
        ExperimentConfig(methods=["unknown"])


def pair(saving=10., cost=1., **changes):
    from experiments.validation_budget.models import PairSample

    return PairSample(**{"native_ms": 100., "candidate_ms": 100. - saving,
                         "pair_wall_ms": cost, "native_rows": 1, "candidate_rows": 1,
                         "native_hash": "x", "candidate_hash": "x", **changes})


@pytest.mark.parametrize(("method", "count"), [("fixed3", 3), ("fixed10", 10)])
def test_fixed_allocation_is_round_robin_and_stops(method, count):
    from experiments.validation_budget.models import ExperimentConfig
    from experiments.validation_budget.policies import next_action

    samples = {"b": [], "a": []}
    visited = []
    for _ in range(30):
        action = next_action(samples, 0, ExperimentConfig(), method)
        if action["candidate"] is None:
            break
        visited.append(action["candidate"])
        samples[action["candidate"]].append(pair())
    assert visited == ["b", "a"] * count


def test_static_admits_at_exact_threshold():
    from experiments.validation_budget.policies import static_admits

    assert static_admits([49., 50., 51.])
    assert not static_admits([49., 49., 50.])


def test_confirmation_has_fixed_count_wins_effect_cost_and_hash_guards():
    from experiments.validation_budget.policies import confirm

    assert not confirm([pair()] * 9, 100, 100)["accepted"]
    assert not confirm([pair()] * 8 + [pair(-1)] * 2, 100, 100)["accepted"]
    assert confirm([pair()] * 9 + [pair(-1)], 100, 100)["accepted"]
    assert not confirm([pair(5)] * 10, 1, 100)["accepted"]
    assert not confirm([pair()] * 10, 1000, 100)["accepted"]
    assert not confirm([pair()] * 9 + [pair(native_hash="other")], 0, 100)["accepted"]


def test_sequential_rejection_uncertainty_limit_and_budget():
    from experiments.validation_budget.models import ExperimentConfig
    from experiments.validation_budget.policies import next_action, select_candidate

    config = ExperimentConfig()
    samples = {"loser": [pair(-5)] * 3, "uncertain": [pair(-10), pair(10), pair(30)]}
    action = next_action(samples, 0, config)
    assert action["candidate"] == "uncertain"
    assert action["reasons"]["loser"] == "nonpositive_upper_heuristic"
    assert select_candidate({"noisy": [pair(50), pair(-50)]}) is None
    assert next_action(samples, 2000, config)["candidate"] is None
    assert next_action({"c": [pair()] * 10}, 0, config)["candidate"] is None
    assert next_action({"bad": [pair(status="timeout")]}, 0, config)["candidate"] is None
    assert next_action({"expensive": [pair(.001, 10)] * 3}, 0, config)["candidate"] is None


def test_shortlist_ignores_plan_hash_and_uses_name_tie_break():
    from experiments.validation_budget.policies import select_candidate

    assert select_candidate({"z": [pair()] * 3, "a": [pair()] * 3}) == "a"


def test_synthetic_winner_may_be_missed_and_is_not_silently_retried():
    from experiments.validation_budget.policies import select_candidate

    # Later measurements might win, but the predeclared rule stops here.
    assert select_candidate({"late-winner": [pair(-1)] * 3}, "budgeted") is None


def test_runner_separates_discovery_confirmation_and_execution(tmp_path):
    from adaptivedb.candidate_search.models import HintSet
    from experiments.validation_budget.models import ExperimentConfig
    from experiments.validation_budget.runner import optimize

    calls = []

    def measure(name, index, phase):
        calls.append((name, index, phase))
        return pair(20 if phase == "discovery" else -1)

    decision = optimize("fixed3", {"a": HintSet(), "b": HintSet(work_mem_kb=65536)},
                        ExperimentConfig(output=tmp_path), measure, lambda: pair())
    assert decision["selected"] is None
    assert decision["shortlisted"] == "a"
    assert len([c for c in calls if c[2] == "discovery"]) == 6
    assert len([c for c in calls if c[2] == "confirmation"]) == 10
    assert {c[0] for c in calls if c[2] == "confirmation"} == {"a"}
    assert decision["optimization_wall_ms"] >= 0


def test_deduplication_preserves_same_plan_different_configuration():
    from experiments.validation_budget.runner import catalogue

    arms, aliases = catalogue([("a", {"work_mem_kb": 1024}),
                               ("b", {"work_mem_kb": 2048}),
                               ("c", {"work_mem_kb": 1024}), ("baseline:native", {})])
    assert list(arms) == ["a", "b"]
    assert aliases["a"] == ["a", "c"]


def test_output_directory_cannot_be_reused(tmp_path):
    from experiments.validation_budget.models import ExperimentConfig
    from experiments.validation_budget.runner import run_block

    with pytest.raises(FileExistsError):
        run_block(ExperimentConfig(output=tmp_path))


def test_budget_overrun_is_charged_and_stops_next_pair(monkeypatch):
    from adaptivedb.candidate_search.models import HintSet
    from experiments.validation_budget import runner
    from experiments.validation_budget.models import ExperimentConfig

    clock = [0.]
    monkeypatch.setattr(runner, "perf_counter", lambda: clock[0])

    def slow_pair(name, index, phase):
        clock[0] += 2.5
        return pair(cost=2500)

    result = runner.optimize("fixed3", {"a": HintSet(), "b": HintSet()},
                             ExperimentConfig(), slow_pair, None)
    assert result["optimization_wall_ms"] == 2500
    assert sum(len(s) for s in result["discovery"].values()) == 1
    assert result["selected"] is None


def test_analysis_charges_full_cost_and_reports_all_horizons():
    from experiments.validation_budget.analyze import summarize_data

    native = [{"wall_ms": 20., "correct": True}] * 10
    hinted = [{"wall_ms": 10., "correct": True}] * 10
    data = {"status": "complete", "queries": [{
        "query_id": "test", "methods": {
            "native": {"optimization_wall_ms": 0., "selected": None, "discovery": {},
                       "confirmation": [], "shortlisted": None},
            "fixed3": {"optimization_wall_ms": 100., "selected": "winner", "discovery": {},
                       "confirmation": [{}] * 10, "shortlisted": "winner"}},
        "execution": {"native": native, "fixed3": hinted}}]}
    result = summarize_data(data, [5, 10])
    fixed = [r for r in result if r["method"] == "fixed3"]
    assert [r["realized_net_ms"] for r in fixed] == [-50., 0.]
    assert fixed[0]["break_even_repetitions"] == 10
    assert fixed[0]["confirmation_rejected"] is False


def test_analysis_does_not_count_failed_executions_as_wins():
    from experiments.validation_budget.analyze import summarize_data

    data = {"queries": [{"query_id": "x",
        "methods": {"native": {"optimization_wall_ms": 0., "selected": None,
                              "shortlisted": None, "discovery": {}, "confirmation": []}},
        "execution": {"native": [{"wall_ms": 0., "correct": False}]}}]}
    with pytest.raises(ValueError, match="execution"):
        summarize_data(data, [1])


def test_cluster_bootstrap_uses_blocks_and_preserves_negative_result():
    from experiments.validation_budget.analyze import block_interval

    assert block_interval([-100.] * 5) == [-100., -100.]
    assert block_interval([1.]) == [1., 1.]


def test_checkpoint_retries_transient_windows_reader_lock(tmp_path, monkeypatch):
    from pathlib import Path

    from experiments.validation_budget.runner import _write

    original = Path.replace
    calls = []

    def transient_lock(self, target):
        calls.append(1)
        if len(calls) == 1:
            raise PermissionError("transient Windows file reader")
        return original(self, target)

    monkeypatch.setattr(Path, "replace", transient_lock)
    _write(tmp_path / "results.json", {"status": "complete"})
    assert (tmp_path / "results.json").read_text().find("complete") >= 0
    assert len(calls) == 2


def test_interrupted_discovery_preserves_completed_samples_and_cost(monkeypatch):
    import copy

    from adaptivedb.candidate_search.models import HintSet
    from experiments.validation_budget import runner
    from experiments.validation_budget.models import ExperimentConfig

    clock, checkpoints = [0.], []
    monkeypatch.setattr(runner, "perf_counter", lambda: clock[0])

    def interrupted(name, index, phase):
        clock[0] += .1
        if index == 1:
            raise KeyboardInterrupt()
        return pair()

    with pytest.raises(KeyboardInterrupt):
        runner.optimize("fixed3", {"a": HintSet()}, ExperimentConfig(),
                        interrupted, None, checkpoint=lambda state: checkpoints.append(copy.deepcopy(state)))
    assert len(checkpoints[-1]["discovery"]["a"]) == 1
    assert checkpoints[-1]["optimization_wall_ms"] == pytest.approx(200)
    assert checkpoints[-1]["aborted"] == "KeyboardInterrupt"


def test_analyzer_rejects_mixed_protocols_and_duplicate_seeds(tmp_path):
    import json

    from experiments.validation_budget.analyze import analyze_runs

    for i in range(2):
        directory = tmp_path / f"run-{i}"
        directory.mkdir()
        (directory / "manifest.json").write_text(json.dumps({
            "config": {"horizons": [1], "seed": 42, "purpose": "evaluation"},
            "protocol_sha256": "same"}))
        (directory / "results.json").write_text(json.dumps({"status": "complete", "queries": []}))
    with pytest.raises(ValueError, match="duplicate"):
        analyze_runs(tmp_path, tmp_path / "duplicates")
    manifest = tmp_path / "run-1/manifest.json"
    manifest.write_text(json.dumps({"config": {"horizons": [1], "seed": 43, "purpose": "evaluation"},
                                    "protocol_sha256": "different"}))
    with pytest.raises(ValueError, match="protocol"):
        analyze_runs(tmp_path, tmp_path / "mixed")


def test_analyzer_rejects_complete_status_with_missing_query_matrix(tmp_path):
    import json

    from experiments.validation_budget.analyze import summarize_run

    (tmp_path / "manifest.json").write_text(json.dumps({
        "config": {"methods": ["native"], "horizons": [1], "seed": 42, "purpose": "evaluation"},
        "protocol_sha256": "test", "fixtures": [{"query_id": "required"}]}))
    (tmp_path / "results.json").write_text(json.dumps({"status": "complete", "queries": []}))
    with pytest.raises(ValueError, match="matrix"):
        summarize_run(tmp_path)
