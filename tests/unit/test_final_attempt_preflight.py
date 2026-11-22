import copy

import pytest

from experiments.final_attempt.preflight import validate


def old_snapshot(endpoint):
    return {"endpoint": endpoint, "active": [], "server_version": "17",
            "settings": {"work_mem": "4096", "jit": "on", "shared_buffers": "16384",
                         "effective_cache_size": "524288", "random_page_cost": "4",
                         "seq_page_cost": "1", "max_parallel_workers_per_gather": "2"},
            "tables": {"crossover_customers": [100, 101], "crossover_orders": [1000, 102]},
            "indexes": [[name, "CREATE INDEX ...", True, True] for name in (
                "crossover_customers_pkey", "crossover_orders_pkey",
                "idx_crossover_customers_segment", "idx_crossover_orders_customer")],
            "queries": {"join_selective": [1, "abc"], "join_broad": [1, "def"]}}


def test_range_query_reference_requires_primary_shadow_match():
    p = old_snapshot(["127.0.0.1", 5432, "db"])
    s = copy.deepcopy(p)
    s["endpoint"] = ["127.0.0.1", 5433, "db"]
    validate(p, s, [1, "range"], [1, "range"])
    with pytest.raises(ValueError):
        validate(p, s, [1, "range"], [1, "different"])
