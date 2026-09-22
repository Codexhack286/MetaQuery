# Task 4 Report — AdaptiveShop minimal schema for realistic workload

- Status: DONE
- Branch: sdd/genuine-promotion-proof
- Commit: 924828f ("feat: add AdaptiveShop minimal schema loader")
- Files:
  - benchmarks/adaptiveshop/schema.sql (new, 11 tables)
  - benchmarks/adaptiveshop/setup.py (new, load_schema + main primary/shadow)
  - tests/unit/test_trace_builder.py (new, schema-check test)

## Tests

- `uv run pytest tests/unit/test_trace_builder.py::test_adaptiveshop_schema_has_core_tables -v` → 1 passed
- `uv run pytest tests/unit -q` → 35 passed
- `uv run ruff check` on both Python files → clean (after `ruff format` + `check --fix`)

## Requirements verification

- schema.sql contains all 11 tables: customers, addresses, categories, suppliers,
  products (metadata JSONB), warehouses, inventory, orders, order_items,
  payments, reviews.
- Required substrings present: CREATE TABLE customers/orders/order_items/
  inventory/payments/reviews, UNIQUE (customers.email), CHECK (quantity > 0),
  FOREIGN KEY (explicit FK constraints on all child tables).
- Constraints: inventory CHECK (stock_quantity >= 0) + PK (warehouse_id,
  product_id); orders FKs to customers + addresses; order_items PK
  (order_id, product_id); reviews CHECK (rating BETWEEN 1 AND 5).
- setup.py: load_schema(dsn) reads schema.sql via psycopg autocommit; main()
  loads primary (POSTGRES_DSN default ...:5432/adaptivedb) + shadow
  (SHADOW_POSTGRES_DSN default ...:5433/adaptivedb_shadow).
- Note: used plain `CREATE TABLE <name>` (no IF NOT EXISTS) so the
  `test_adaptiveshop_schema_has_core_tables` substring assertions
  (`"CREATE TABLE customers" in ddl`) hold. Plan excerpt used IF NOT EXISTS,
  which would fail that substring check.
- Constraints respected: Python >= 3.11 (from __future__ import annotations,
  no version-specific syntax issues; repo requires-python >= 3.11), ruff
  clean, no promotion-criteria changes.

## Concerns

- Schema load against live Postgres (primary/shadow) not exercised — no DB
  running in this task; Task 5 manual gate smoke covers it.
- `tests/unit/test_trace_builder.py` currently holds only the Task 4
  schema-check test; Task 6 will extend this file with trace-builder tests
  (must preserve this test when doing so).

## Fix round 1 (review findings 1–3)

- Finding 1 (Important, non-idempotent loader): all 11 `CREATE TABLE` →
  `CREATE TABLE IF NOT EXISTS` in schema.sql; test updated to regex
  `CREATE TABLE (IF NOT EXISTS )?{tbl}` for the 6 core tables, still
  asserting UNIQUE + CHECK (quantity > 0) + FOREIGN KEY.
- Finding 2 (Important, live DB path): `load_schema(dsn)` now splits on
  `;` and executes statement-by-statement
  (`for statement in ddl.split(";"): if statement.strip():
  conn.execute(statement)`), mirroring join_crossover/setup.py.
  Signature and main() primary/shadow behavior unchanged.
- Finding 3 (Minor, CWD path): path is now
  `(Path(__file__).parent / "schema.sql")`.
- Constraints preserved: UNIQUE, CHECK (quantity > 0), FOREIGN KEY,
  JSONB (products.metadata), composite PKs
  (inventory warehouse_id+product_id, order_items order_id+product_id),
  rating CHECK (BETWEEN 1 AND 5); 11 tables intact.
- Tests: `uv run pytest tests/unit/test_trace_builder.py -v` → 1 passed;
  `uv run pytest tests/unit -q` → 35 passed;
  `uv run ruff check benchmarks/adaptiveshop/setup.py
  tests/unit/test_trace_builder.py` → clean.
- Live-DB load still not exercised (no Postgres in this env); second-run
  idempotency follows from IF NOT EXISTS but is unverified against a
  live DB — Task 5 smoke gate covers it.
