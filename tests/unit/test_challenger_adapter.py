from contextlib import contextmanager

import pytest

from experiments.challenger import adapter


class FakeConn:
    def __init__(self):
        self.commands = []
        self.transactions = []

    @contextmanager
    def transaction(self, **kwargs):
        self.transactions.append(kwargs)
        yield

    def execute(self, command, params=None):
        self.commands.append((command, params))
        return self

    def fetchone(self):
        return ([{"Plan": {"Node Type": "Seq Scan", "Total Cost": 42}}],)


def test_explain_is_read_only_and_uses_only_known_fixture():
    conn = FakeConn()
    result = adapter.explain_fixture(conn, "join_selective", None, 1500)
    assert result["cost"] == 42
    assert result["plan_hash"]
    assert conn.commands[0][0] == "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
    assert "statement_timeout" in conn.commands[1][0]
    assert conn.commands[1][1] == ("1500",)
    assert conn.commands[2][0].startswith("EXPLAIN (FORMAT JSON) SELECT")
    assert all("ANALYZE" not in command for command, _ in conn.commands)


def test_unknown_fixture_and_invalid_timeout_never_execute():
    conn = FakeConn()
    with pytest.raises(ValueError):
        adapter.explain_fixture(conn, "SELECT 1; DROP TABLE orders", None, 1000)
    with pytest.raises(ValueError):
        adapter.explain_fixture(conn, "join_selective", None, 0)
    assert conn.commands == []
