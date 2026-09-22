import re
from pathlib import Path


def test_adaptiveshop_schema_has_core_tables():
    ddl = Path("benchmarks/adaptiveshop/schema.sql").read_text()
    for tbl in [
        "customers",
        "orders",
        "order_items",
        "inventory",
        "payments",
        "reviews",
    ]:
        assert re.search(rf"CREATE TABLE (IF NOT EXISTS )?{tbl}\b", ddl), (
            f"missing table {tbl}"
        )
    assert "UNIQUE" in ddl and "CHECK (quantity > 0)" in ddl
    assert "FOREIGN KEY" in ddl


def test_build_traces_schema(tmp_path):
    import json

    from experiments.trace_builder import build_traces

    src = Path("experiments/results/join-sweep/results.json")
    out = tmp_path / "traces.jsonl"
    summary = build_traces([src], out)
    assert summary["num_rows"] > 0
    assert summary["num_promoted"] >= 0
    lines = out.read_text().splitlines()
    first = lines[0]
    assert "query_template" in first and "net_benefit_ms" in first
    assert "actual_ms" in first
    rows = [json.loads(line) for line in lines]
    assert any(r.get("promoted") for r in rows), (
        "expected at least one promoted row from measured_improvement+correct source"
    )


def test_split_by_template(tmp_path):
    import json

    from experiments.trace_builder import split_by_template

    traces = tmp_path / "traces.jsonl"
    rows = [
        {"query_template": "alpha:1", "selectivity": 1},
        {"query_template": "alpha:5", "selectivity": 5},
        {"query_template": "beta:1", "selectivity": 1},
    ]
    traces.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    out_train = tmp_path / "train.jsonl"
    out_test = tmp_path / "test.jsonl"
    summary = split_by_template(traces, ["beta"], out_train, out_test)
    assert summary == {"train_rows": 2, "test_rows": 1}
    train = [json.loads(line) for line in out_train.read_text().splitlines()]
    test = [json.loads(line) for line in out_test.read_text().splitlines()]
    assert [r["query_template"] for r in train] == ["alpha:1", "alpha:5"]
    assert [r["query_template"] for r in test] == ["beta:1"]


def test_ml_ready_gate():
    from experiments.trace_builder import ml_ready

    assert ml_ready(num_promoted=2, num_templates=1, trials_per_cell=3)["ready"] is False
    assert ml_ready(num_promoted=12, num_templates=4, trials_per_cell=5)["ready"] is True
