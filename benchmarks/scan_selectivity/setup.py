"""Load a controlled scan-selectivity workload into primary and shadow PostgreSQL."""
from __future__ import annotations

import argparse
import os

import psycopg

_SQL = """
DROP TABLE IF EXISTS scan_orders;
CREATE TABLE scan_orders (
    order_id INTEGER PRIMARY KEY,
    status TEXT NOT NULL,
    amount NUMERIC NOT NULL,
    payload TEXT NOT NULL
);
INSERT INTO scan_orders
SELECT key,
       CASE
           WHEN key %% 1000 = 0 THEN 'RARE'
           WHEN key %% 20 = 0 THEN 'MEDIUM'
           WHEN key %% 5 < 2 THEN 'COMMON'
           ELSE 'OTHER'
       END,
       (key %% 10000) + 1,
       repeat('x', 128)
FROM generate_series(1, %(rows)s) AS row_data(key);
CREATE INDEX idx_scan_orders_status ON scan_orders (status);
ANALYZE scan_orders;
"""


def load_fixture(dsn: str, rows: int) -> None:
    if rows < 1000:
        raise ValueError("rows must be at least 1000")
    with psycopg.connect(dsn, autocommit=True) as connection:
        for statement in _SQL.split(";"):
            if statement.strip():
                connection.execute(statement, {"rows": rows})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=200_000)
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
    load_fixture(args.dsn, args.rows)
    load_fixture(args.shadow_dsn, args.rows)
    print(f"Loaded scan-selectivity fixture ({args.rows} rows) into primary and shadow databases.")


if __name__ == "__main__":
    main()