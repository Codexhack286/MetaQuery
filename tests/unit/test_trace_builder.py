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
    from experiments.trace_builder import build_traces

    src = Path("experiments/results/join-sweep/results.json")
    out = tmp_path / "traces.jsonl"
    summary = build_traces([src], out)
    assert summary["num_rows"] > 0
    assert summary["num_promoted"] >= 0
    first = out.read_text().splitlines()[0]
    assert "query_template" in first and "net_benefit_ms" in first


def test_ml_ready_gate():
    from experiments.trace_builder import ml_ready

    assert ml_ready(num_promoted=2, num_templates=1, trials_per_cell=3)["ready"] is False
    assert ml_ready(num_promoted=12, num_templates=4, trials_per_cell=5)["ready"] is True
