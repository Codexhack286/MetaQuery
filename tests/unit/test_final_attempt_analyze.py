import copy
import json

from experiments.challenger.journal import read_journal
from experiments.final_attempt import analyze, runner
from experiments.final_attempt.evaluation import schedule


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


def worker(native_ms=10, policy_ms=5, accepted=False, opportunity_ms=10):
    def run(request):
        if request["kind"] == "opportunity":
            selected = "join:nestloop-only" if accepted else None
            return {
                "status": "accepted" if accepted else "nonpositive_net",
                "selected": selected, "wall_ms": opportunity_ms,
                "payload": {"decision": {"saving_ms": 100.0}, "events": [
                    {"kind": "admission", "status": "ok", "rows": 1, "result_hash": "x"}
                ]},
            }
        samples = [
            {"index": index, "method": method, "status": "ok", "rows": 1,
             "result_hash": "x", "wall_ms": native_ms if method == "native" else policy_ms}
            for index, method in schedule(request["horizon"], request["seed"])
        ]
        total = sum(sample["wall_ms"] for sample in samples)
        return {"status": "complete", "wall_ms": total + 10,
                "payload": {"samples": samples}}
    return run


def make_root(tmp_path, **kwargs):
    root = tmp_path / "root"
    root.mkdir()
    for seed in (52, 53, 54):
        result = runner.run_block(root / f"block-{seed}", seed, preflight, worker(**kwargs))
        assert result["status"] == "complete"
    return root


def test_complete_unpromoted_root_is_reported_without_a_win(tmp_path):
    result = analyze.summarize(make_root(tmp_path))
    assert result["status"] == "complete"
    assert len(result["results"]) == 6
    assert all(row["blocks"] == 3 for row in result["results"])
    assert all(row["gross_saving_ms"] == 0 for row in result["results"])
    assert all(row["net_deployment_ms"] < 0 for row in result["results"])
    assert result["claim"]["cost_complete_improvement"] is False
    assert "workload_projection" not in result


def test_favorable_gross_is_separate_from_full_cost_result(tmp_path):
    result = analyze.summarize(make_root(tmp_path, accepted=True, opportunity_ms=100))
    assert all(row["gross_saving_ms"] > 0 for row in result["results"])
    assert all(row["net_study_ms"] < 0 for row in result["results"])
    assert result["claim"]["cost_complete_improvement"] is False


def test_all_positive_groups_are_required_for_claim(tmp_path):
    result = analyze.summarize(make_root(tmp_path, accepted=True, opportunity_ms=1))
    assert result["claim"]["cost_complete_improvement"] is True


def test_missing_block_censors_the_root(tmp_path):
    root = make_root(tmp_path)
    for path in (root / "block-54").glob("*"):
        path.unlink()
    (root / "block-54").rmdir()
    result = analyze.summarize(root)
    assert result["status"] == "incomplete"
    assert result["claim"]["cost_complete_improvement"] is False
    assert {item["seed"] for item in result["censored"]} == {54}


def test_inconsistent_source_hashes_invalidate_evidence(tmp_path):
    root = make_root(tmp_path)
    path = root / "block-53" / "block.jsonl"
    records = read_journal(path)
    for record in records:
        if record["event"].get("kind") == "block_start":
            record["event"]["source_sha256"]["experiments/final_attempt/runner.py"] = "0" * 64
    path.write_text("".join(json.dumps(record, separators=(",", ":")) + "\n"
                            for record in records), encoding="utf-8", newline="\n")
    result = analyze.summarize(root)
    assert result["status"] == "incomplete"
    assert result["claim"]["cost_complete_improvement"] is False
    assert any(item["reason"] == "source_changed" for item in result["censored"])


def test_tampered_sample_hash_censors_block(tmp_path):
    root = make_root(tmp_path)
    path = root / "block-52" / "block.jsonl"
    records = read_journal(path)
    for record in records:
        event = record["event"]
        if event.get("kind") == "evaluation_end" and event["query_id"] == "join_broad":
            event["evaluation"]["payload"]["samples"][0]["result_hash"] = "tampered"
            break
    path.write_text("".join(json.dumps(record, separators=(",", ":")) + "\n"
                            for record in records), encoding="utf-8", newline="\n")
    result = analyze.summarize(root)
    assert result["status"] == "incomplete"
    assert result["claim"]["cost_complete_improvement"] is False
    assert any(item["seed"] == 52 for item in result["censored"])
