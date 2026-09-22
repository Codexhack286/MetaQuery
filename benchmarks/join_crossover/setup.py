"""Load a controlled join-strategy crossover workload."""
from __future__ import annotations

import argparse
import os

import psycopg

_SQL = """
DROP TABLE IF EXISTS crossover_orders, crossover_customers;
CREATE TABLE crossover_customers (
    customer_id INTEGER PRIMARY KEY,
    segment TEXT NOT NULL
);
CREATE TABLE crossover_orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES crossover_customers,
    amount NUMERIC NOT NULL
);
INSERT INTO crossover_customers
SELECT key,
       CASE WHEN (key * %(seed)s) %% 100 = 0 THEN 'TARGET' ELSE 'GENERAL' END
FROM generate_series(1, %(customers)s) AS customer_row(key);
INSERT INTO crossover_orders
SELECT key,
       ((key - 1) %% %(customers)s) + 1,
       ((key %% 10000) + 1)::numeric
FROM generate_series(1, %(orders)s) AS order_row(key);
CREATE INDEX idx_crossover_customers_segment ON crossover_customers (segment);
CREATE INDEX idx_crossover_orders_customer ON crossover_orders (customer_id);
ANALYZE crossover_customers;
ANALYZE crossover_orders;
"""


def load_fixture(dsn: str, customers: int, orders: int, seed: int = 42) -> None:
    if customers < 1000 or orders < customers:
        raise ValueError("customers must be >= 1000 and orders must be >= customers")
    params = {"customers": customers, "orders": orders, "seed": seed}
    with psycopg.connect(dsn, autocommit=True) as connection:
        for statement in _SQL.split(";"):
            if statement.strip():
                connection.execute(statement, params)


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customers", type=int, default=100_000)
    parser.add_argument("--orders", type=int, default=2_000_000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--preset",
        type=str,
        default=None,
        choices=["small", "medium", "large"],
        help="Optional size preset (small: 10k/100k, medium: 100k/1M, large: 200k/2M). "
        "When given, overrides --customers/--orders; when omitted, --customers/--orders are used as-is.",
    )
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
    return parser


def main() -> None:
    args = create_parser().parse_args()
    # small: 10k/100k, medium: 100k/1M, large: 200k/2M — override customers/orders if preset given
    presets = {
        "small": (10_000, 100_000),
        "medium": (100_000, 1_000_000),
        "large": (200_000, 2_000_000),
    }
    if args.preset is not None and args.preset in presets:
        args.customers, args.orders = presets[args.preset]
    load_fixture(args.dsn, args.customers, args.orders, seed=args.seed)
    load_fixture(args.shadow_dsn, args.customers, args.orders, seed=args.seed)
    print(f"Loaded join crossover fixture ({args.customers} customers, {args.orders} orders).")


if __name__ == "__main__":
    main()