import copy
import json

from experiments.challenger.journal import read_journal
from experiments.final_attempt import smoke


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


def worker(hash_value="x"):
    def run(request):
        if request["kind"] == "opportunity":
            return {"status": "accepted", "selected": "join:nestloop-only",
                    "wall_ms": 10, "payload": {"decision": {"saving_ms": 100.0}}}
        samples = [{"index": index, "method": method, "status": "ok", "rows": 1,
                    "result_hash": hash_value, "wall_ms": 1}
                   for index, method in [(0, "native"), (0, "policy"),
                                         (1, "policy"), (1, "native")]]
        return {"status": "smoke_complete", "wall_ms": 20,
                "payload": {"samples": samples}}
    return run


def test_smoke_is_unpooled_shortened_and_reconciled(tmp_path):
    root = tmp_path / "smoke"
    result = smoke.run(root, preflight, worker())
    assert result["status"] == "complete"
    assert result["selected"] == "join:nestloop-only"
    records = [record["event"] for record in read_journal(root / "smoke.jsonl")]
    assert records[0]["kind"] == "smoke_start"
    assert records[0]["pooled"] is False and records[0]["pairs"] == 2
    assert records[-1]["kind"] == "smoke_end"
    summary = json.loads((root / "smoke_summary.json").read_text(encoding="utf-8"))
    assert summary["status"] == "complete"
    assert summary["pooled"] is False


def test_smoke_result_mismatch_is_incomplete(tmp_path):
    result = smoke.run(tmp_path / "smoke", preflight, worker(hash_value="wrong"))
    assert result["status"] == "incomplete"
    assert result["selected"] is None


def test_smoke_refuses_existing_root(tmp_path):
    root = tmp_path / "smoke"
    root.mkdir()
    (root / "keep.txt").write_text("existing", encoding="utf-8")
    try:
        smoke.run(root, preflight, worker())
    except FileExistsError:
        pass
    else:
        raise AssertionError("existing smoke root was overwritten")
    assert (root / "keep.txt").read_text(encoding="utf-8") == "existing"
