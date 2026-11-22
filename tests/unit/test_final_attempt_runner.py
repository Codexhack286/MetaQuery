import copy

from experiments.final_attempt import runner
from experiments.final_attempt.evaluation import schedule
from experiments.final_attempt.protocol import schedule as opportunity_schedule


def snapshot(endpoint):
    return {"endpoint": endpoint, "active": [], "server_version": "17",
            "settings": {"work_mem": "4096", "jit": "on", "shared_buffers": "16384",
                         "effective_cache_size": "524288", "random_page_cost": "4",
                         "seq_page_cost": "1", "max_parallel_workers_per_gather": "2"},
            "tables": {"crossover_customers": [100, 101], "crossover_orders": [1000, 102]},
            "indexes": [[name, "CREATE INDEX ...", True, True] for name in (
                "crossover_customers_pkey", "crossover_orders_pkey",
                "idx_crossover_customers_segment", "idx_crossover_orders_customer")],
            "queries": {"join_selective": [1, "x"], "join_broad": [1, "x"]}}


def preflight():
    primary = snapshot(["127.0.0.1", 5432, "db"])
    shadow = copy.deepcopy(primary)
    shadow["endpoint"] = ["127.0.0.1", 5433, "db"]
    return {"primary": primary, "shadow": shadow,
            "primary_range": [1, "x"], "shadow_range": [1, "x"]}


def test_block_keeps_six_independent_decisions_and_balanced_evaluation(tmp_path):
    calls = []

    def worker(request):
        calls.append((request["kind"], request["query_id"], request["horizon"]))
        if request["kind"] == "opportunity":
            return {"status": "nonpositive_net", "selected": None, "wall_ms": 20,
                    "payload": {"events": [
                        {"kind": "admission", "status": "ok", "rows": 1, "result_hash": "x"}
                    ]}}
        samples = [{"index": i, "method": method, "status": "ok", "rows": 1,
                    "result_hash": "x", "wall_ms": 1}
                   for i, method in schedule(request["horizon"], request["seed"])]
        return {"status": "complete", "wall_ms": 2 * request["horizon"] + 10,
                "payload": {"samples": samples}}

    result = runner.run_block(tmp_path / "block", 52, preflight, worker)
    assert result["status"] == "complete"
    assert [(x["query_id"], x["horizon"]) for x in result["records"]] == opportunity_schedule(52)
    assert all(r["summary"]["status"] == "unpromoted" for r in result["records"])
    assert len([c for c in calls if c[0] == "opportunity"]) == 6
    assert len([c for c in calls if c[0] == "evaluation"]) == 6


def test_timeout_censors_remaining_identities(tmp_path):
    result = runner.run_block(tmp_path / "block", 52, preflight,
                              lambda request: {"status": "timeout", "wall_ms": 100})
    assert result["status"] == "incomplete"
    assert len(result["records"]) == 6
    assert result["records"][0]["status"] == "timeout"
    assert all(r["status"] == "not_attempted" for r in result["records"][1:])


def test_output_collision_preserves_existing_root(tmp_path):
    output = tmp_path / "block"
    output.mkdir()
    (output / "keep.txt").write_text("existing", encoding="utf-8")
    try:
        runner.run_block(output, 52, preflight,
                         lambda request: {"status": "timeout", "wall_ms": 1})
    except FileExistsError:
        pass
    else:
        raise AssertionError("existing output was overwritten")
    assert (output / "keep.txt").read_text(encoding="utf-8") == "existing"


def test_preflight_mismatch_records_nothing(tmp_path, monkeypatch):
    bad = copy.deepcopy(preflight())
    bad["shadow_range"] = [1, "different"]
    output = tmp_path / "block"
    try:
        runner.run_block(output, 52, lambda: bad,
                         lambda request: {"status": "timeout", "wall_ms": 1})
    except ValueError:
        pass
    else:
        raise AssertionError("mismatched preflight was accepted")
    assert not output.exists()


def test_source_change_stops_block_and_censors_remaining(tmp_path, monkeypatch):
    calls = 0

    def hashes():
        nonlocal calls
        calls += 1
        return ({"runner.py": "0" * 64} if calls <= 2
                else runner_real_hashes())

    def worker(request):
        if request["kind"] == "opportunity":
            return {"status": "nonpositive_net", "selected": None, "wall_ms": 20,
                    "payload": {"events": []}}
        samples = [{"index": i, "method": method, "status": "ok", "rows": 1,
                    "result_hash": "x", "wall_ms": 1}
                   for i, method in schedule(request["horizon"], request["seed"])]
        return {"status": "complete", "wall_ms": 2 * request["horizon"] + 10,
                "payload": {"samples": samples}}

    runner_real_hashes = runner.source_hashes
    monkeypatch.setattr(runner, "source_hashes", hashes)
    result = runner.run_block(tmp_path / "block", 52, preflight, worker)
    assert result["status"] == "incomplete"
    assert result["records"][0]["status"] == "complete"
    assert all(r["status"] == "not_attempted" for r in result["records"][1:])


def test_experiment_runs_exactly_three_seed_blocks_and_refuses_overwrite(tmp_path):
    def worker(request):
        if request["kind"] == "opportunity":
            return {"status": "nonpositive_net", "selected": None, "wall_ms": 1,
                    "payload": {"events": []}}
        samples = [{"index": i, "method": method, "status": "ok", "rows": 1,
                    "result_hash": "x", "wall_ms": 1}
                   for i, method in schedule(request["horizon"], request["seed"])]
        return {"status": "complete", "wall_ms": 2 * request["horizon"] + 10,
                "payload": {"samples": samples}}

    root = tmp_path / "experiment"
    result = runner.run_experiment(root, preflight, worker)
    assert result["status"] == "complete"
    assert [block["seed"] for block in result["blocks"]] == [52, 53, 54]
    assert all((root / f"block-{seed}" / "block.jsonl").is_file()
               for seed in (52, 53, 54))
    assert (root / "experiment.jsonl").is_file()
    try:
        runner.run_experiment(root, preflight, worker)
    except FileExistsError:
        pass
    else:
        raise AssertionError("existing experiment root was overwritten")
