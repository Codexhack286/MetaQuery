import copy

import pytest

from experiments.challenger.block import run_block
from experiments.challenger.journal import read_journal


def snapshot(endpoint):
    return {"endpoint": endpoint, "active": [], "server_version": "17.6",
            "settings": {"work_mem": "4096", "jit": "on", "shared_buffers": "16384",
                         "effective_cache_size": "524288", "random_page_cost": "4",
                         "seq_page_cost": "1", "max_parallel_workers_per_gather": "2"},
            "tables": {"crossover_customers": [100, 101],
                       "crossover_orders": [1000, 102]},
            "indexes": [[name, "CREATE INDEX ...", True, True] for name in (
                "crossover_customers_pkey", "crossover_orders_pkey",
                "idx_crossover_customers_segment", "idx_crossover_orders_customer")],
            "queries": {"join_selective": [1, "abc"], "join_broad": [1, "def"]}}


def pair():
    primary = snapshot(["127.0.0.1", 5432, "db"])
    shadow = copy.deepcopy(primary)
    shadow["endpoint"] = ["127.0.0.1", 5433, "db"]
    return primary, shadow


def test_block_retains_decisions_and_charges_coordinator_time(tmp_path):
    clock = [0.0]

    def now():
        clock[0] += 1
        return clock[0]

    def opportunity(query, cap_ms, path):
        return {"status": "nonpositive_net", "selected": None, "cost_ms": 1}

    def execute(query, name, index, method):
        return {"status": "ok", "rows": 1,
                "result_hash": "abc" if query == "join_selective" else "def",
                "wall_ms": 1}

    path = tmp_path / "block"
    result = run_block(path, ["join_selective"], 2, 5000, 42, pair,
                       opportunity, execute, now=now)
    assert result["status"] == "complete"
    record = result["queries"][0]
    assert record["optimization_ms"] >= 1
    assert record["net_ms"] == record["native_ms"] - record["policy_ms"] - record["optimization_ms"]
    assert [x["method"] for x in record["samples"]] == ["native", "policy", "policy", "native"]
    assert read_journal(path / "block.jsonl")[-1]["event"]["kind"] == "block_end"
    with pytest.raises(FileExistsError):
        run_block(path, ["join_selective"], 2, 5000, 42, pair, opportunity, execute, now=now)


def test_block_refuses_preflight_mismatch_without_creating_root(tmp_path):
    def bad_preflight():
        primary, shadow = pair()
        shadow["tables"]["crossover_orders"] = [1000, 999]
        return primary, shadow

    path = tmp_path / "block"
    with pytest.raises(ValueError):
        run_block(path, ["join_selective"], 2, 5000, 42, bad_preflight, None, None)
    assert not path.exists()


def test_block_censors_timeout_and_does_not_execute(tmp_path):
    def opportunity(query, cap_ms, path):
        return {"status": "timeout", "selected": None, "cost_ms": 100}

    def execute(*args):
        raise AssertionError("must not execute")

    result = run_block(tmp_path / "block", ["join_broad"], 2, 5000, 42,
                       pair, opportunity, execute)
    assert result["status"] == "incomplete"
    assert result["queries"][0]["status"] == "timeout"
    assert result["queries"][0]["net_ms"] is None


def test_aborted_block_retains_all_query_identities(tmp_path):
    def opportunity(query, cap_ms, path):
        return {"status": "timeout", "selected": None, "cost_ms": 100}

    result = run_block(tmp_path / "block", ["join_broad", "join_selective"], 2, 5000,
                       42, pair, opportunity, lambda *args: None)
    assert result["status"] == "incomplete"
    assert {r["query_id"] for r in result["queries"]} == {"join_broad", "join_selective"}
    assert [r["status"] for r in result["queries"]].count("not_attempted") == 1


def test_block_counterbalances_first_method_by_seed(tmp_path):
    calls = []

    def opportunity(query, cap_ms, path):
        return {"status": "nonpositive_net", "selected": None, "cost_ms": 1}

    def execute(query, name, index, method):
        calls.append(method)
        return {"status": "ok", "rows": 1, "result_hash": "abc", "wall_ms": 1}

    run_block(tmp_path / "block", ["join_selective"], 2, 5000, 43,
              pair, opportunity, execute)
    assert calls == ["policy", "native", "native", "policy"]


def test_block_rejects_policy_when_collector_cost_eliminates_benefit(tmp_path):
    clock = [0.0]
    names = []

    def now():
        clock[0] += 10
        return clock[0]

    def opportunity(query, cap_ms, path):
        return {"status": "accepted", "selected": "join:nestloop-only", "cost_ms": 1,
                "worker_result": {"decision": {"saving_ms": 0.1}}}

    def execute(query, name, index, method):
        names.append(name)
        return {"status": "ok", "rows": 1, "result_hash": "abc"}

    result = run_block(tmp_path / "block", ["join_selective"], 1, 5000, 42,
                       pair, opportunity, execute, now=now)
    assert result["status"] == "complete"
    assert names == [None, None]


def test_decision_checkpoint_cost_is_charged_before_use(tmp_path):
    clock = [0.0]
    names = []

    def now():
        clock[0] += 10
        return clock[0]

    def opportunity(query, cap_ms, path):
        return {"status": "accepted", "selected": "join:nestloop-only", "cost_ms": 1,
                "worker_result": {"decision": {"saving_ms": 0.75}}}

    def execute(query, name, index, method):
        names.append(name)
        return {"status": "ok", "rows": 1, "result_hash": "abc"}

    run_block(tmp_path / "block", ["join_selective"], 1, 5000, 42,
              pair, opportunity, execute, now=now)
    assert names == [None, None]
