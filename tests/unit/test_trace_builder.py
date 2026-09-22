from pathlib import Path


def test_adaptiveshop_schema_has_core_tables():
    ddl = Path("benchmarks/adaptiveshop/schema.sql").read_text()
    for tbl in [
        "CREATE TABLE customers",
        "CREATE TABLE orders",
        "CREATE TABLE order_items",
        "CREATE TABLE inventory",
        "CREATE TABLE payments",
        "CREATE TABLE reviews",
    ]:
        assert tbl in ddl
    assert "UNIQUE" in ddl and "CHECK (quantity > 0)" in ddl
    assert "FOREIGN KEY" in ddl
