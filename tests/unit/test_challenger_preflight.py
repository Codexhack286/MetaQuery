import copy

import pytest

from experiments.challenger.preflight import inspect_connection, supervised_preflight, validate_pair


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


def test_valid_fixture_pair_passes():
    primary = snapshot(["127.0.0.1", 5432, "db"])
    shadow = snapshot(["127.0.0.1", 5433, "db"])
    validate_pair(primary, shadow)


@pytest.mark.parametrize("change", ["data", "index", "settings", "result", "active", "endpoint"])
def test_invalid_fixture_pair_is_rejected(change):
    primary = snapshot(["127.0.0.1", 5432, "db"])
    shadow = copy.deepcopy(primary)
    shadow["endpoint"] = ["127.0.0.1", 5433, "db"]
    if change == "data":
        shadow["tables"]["crossover_orders"][1] += 1
    elif change == "index":
        shadow["indexes"] = []
    elif change == "settings":
        shadow["settings"]["work_mem"] = "8000"
    elif change == "result":
        shadow["queries"]["join_broad"] = [1, "other"]
    elif change == "active":
        shadow["active"] = [123]
    elif change == "endpoint":
        shadow["endpoint"] = primary["endpoint"]
    with pytest.raises(ValueError):
        validate_pair(primary, shadow)


def test_empty_or_missing_evidence_fails_closed():
    primary = snapshot(["127.0.0.1", 5432, "db"])
    shadow = snapshot(["127.0.0.1", 5433, "db"])
    primary["tables"]["crossover_orders"] = [0, None]
    shadow["tables"]["crossover_orders"] = [0, None]
    with pytest.raises(ValueError):
        validate_pair(primary, shadow)


def test_equally_missing_index_still_fails_preflight():
    primary = snapshot(["127.0.0.1", 5432, "db"])
    shadow = snapshot(["127.0.0.1", 5433, "db"])
    primary["indexes"].pop()
    shadow["indexes"].pop()
    with pytest.raises(ValueError):
        validate_pair(primary, shadow)


def test_equally_invalid_index_still_fails_preflight():
    primary = snapshot(["127.0.0.1", 5432, "db"])
    shadow = snapshot(["127.0.0.1", 5433, "db"])
    primary["indexes"][0][2] = False
    shadow["indexes"][0][2] = False
    with pytest.raises(ValueError):
        validate_pair(primary, shadow)


def test_equally_missing_optimizer_setting_fails_preflight():
    primary = snapshot(["127.0.0.1", 5432, "db"])
    shadow = snapshot(["127.0.0.1", 5433, "db"])
    del primary["settings"]["work_mem"]
    del shadow["settings"]["work_mem"]
    with pytest.raises(ValueError):
        validate_pair(primary, shadow)


def test_inspection_uses_read_only_and_fixed_queries():
    from contextlib import contextmanager

    class Connection:
        def __init__(self):
            self.calls = []
            self.current = ""

        @contextmanager
        def transaction(self):
            yield

        def execute(self, sql, params=None):
            self.calls.append((sql, params))
            self.current = sql
            return self

        def fetchone(self):
            if "inet_server_addr" in self.current:
                return ("127.0.0.1", 5432, "db", "17.6")
            return (100, 5)

        def fetchall(self):
            if "pg_stat_activity" in self.current:
                return []
            if "pg_settings" in self.current:
                return [("jit", "on")]
            if "pg_indexes" in self.current:
                return [("index", "definition", True, True)]
            return [(3, 100)]

    conn = Connection()
    result = inspect_connection(conn)
    assert conn.calls[0][0] == "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
    assert set(result["queries"]) == {"join_selective", "join_broad"}
    assert all("DROP" not in sql and "CREATE" not in sql for sql, _ in conn.calls)


def test_supervised_preflight_refuses_timeout_or_unverified_cleanup(monkeypatch):
    from experiments.challenger import preflight

    monkeypatch.setattr(preflight, "run_process",
                        lambda *a, **k: {"status": "timeout", "stdout": ""})
    monkeypatch.setattr(preflight, "session_quiescent", lambda *a: True)
    with pytest.raises(RuntimeError, match="timeout"):
        supervised_preflight()

    monkeypatch.setattr(preflight, "run_process",
                        lambda *a, **k: {"status": "ok", "stdout": "[]"})
    monkeypatch.setattr(preflight, "session_quiescent", lambda role, tag: role != "shadow")
    with pytest.raises(RuntimeError, match="cleanup"):
        supervised_preflight()
