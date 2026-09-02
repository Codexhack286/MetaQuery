"""Load a correlated-predicate join workload for plan-misestimation experiments."""
from __future__ import annotations

import argparse
import os

import psycopg

_SQL = """
DROP TABLE IF EXISTS mis_orders, mis_customers;
CREATE TABLE mis_customers (
    customer_id INTEGER PRIMARY KEY,
    region TEXT NOT NULL,
    segment TEXT NOT NULL
);
CREATE TABLE mis_orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES mis_customers,
    amount NUMERIC NOT NULL
);
INSERT INTO mis_customers
SELECT key,
       CASE WHEN key %% 100 = 0 THEN 'SOUTH' ELSE 'NORTH' END,
       CASE WHEN key %% 100 = 0 THEN 'PREMIUM' ELSE 'BASIC' END
FROM generate_series(1, %(customers)s) AS customer_row(key);
INSERT INTO mis_orders
SELECT key,
       ((key - 1) %% %(customers)s) + 1,
       ((key %% 10000) + 1)::numeric
FROM generate_series(1, %(orders)s) AS order_row(key);
CREATE INDEX idx_mis_orders_customer ON mis_orders (customer_id);
ANALYZE mis_customers;
ANALYZE mis_orders;
"""


def load_fixture(dsn: str, customers: int, orders: int) -> None:
    if customers < 1000 or orders < customers:
        raise ValueError("customers must be >= 1000 and orders must be >= customers")
    params = {"customers": customers, "orders": orders}
    with psycopg.connect(dsn, autocommit=True) as connection:
        for statement in _SQL.split(";"):
            if statement.strip():
                connection.execute(statement, params)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customers", type=int, default=100_000)
    parser.add_argument("--orders", type=int, default=1_000_000)
    parser.add_argument(
        "--dsn",
        default=os.getenv(
            "POSTGRES_DSN",
            "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb",
        ),
    )
    parser.add_argument(
        "--shadow-dsn",
        default=os.getenv(
            "SHADOW_POSTGRES_DSN",
            "postgresql://adaptivedb:adaptivedb_secret@localhost:5433/adaptivedb_shadow",
        ),
    )
    args = parser.parse_args()
    load_fixture(args.dsn, args.customers, args.orders)
    load_fixture(args.shadow_dsn, args.customers, args.orders)
    print(f"Loaded misestimation fixture ({args.customers} customers, {args.orders} orders).")


if __name__ == "__main__":
    main()