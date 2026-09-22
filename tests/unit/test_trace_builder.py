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
