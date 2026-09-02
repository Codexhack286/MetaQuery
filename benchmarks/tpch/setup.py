"""Load a deterministic, scaled TPC-H-compatible fixture into PostgreSQL."""
from __future__ import annotations

import argparse
import os

import psycopg

_DDL = """
DROP TABLE IF EXISTS lineitem, orders, customer, part, supplier, nation, region CASCADE;
CREATE TABLE region (r_regionkey INTEGER PRIMARY KEY, r_name TEXT NOT NULL);
CREATE TABLE nation (
    n_nationkey INTEGER PRIMARY KEY,
    n_name TEXT NOT NULL,
    n_regionkey INTEGER NOT NULL REFERENCES region
);
CREATE TABLE supplier (
    s_suppkey INTEGER PRIMARY KEY,
    s_name TEXT NOT NULL,
    s_nationkey INTEGER NOT NULL REFERENCES nation,
    s_acctbal NUMERIC NOT NULL
);
CREATE TABLE part (
    p_partkey INTEGER PRIMARY KEY,
    p_name TEXT NOT NULL,
    p_mfgr TEXT NOT NULL,
    p_size INTEGER NOT NULL,
    p_retailprice NUMERIC NOT NULL
);
CREATE TABLE customer (
    c_custkey INTEGER PRIMARY KEY,
    c_name TEXT NOT NULL,
    c_nationkey INTEGER NOT NULL REFERENCES nation,
    c_acctbal NUMERIC NOT NULL
);
CREATE TABLE orders (
    o_orderkey INTEGER PRIMARY KEY,
    o_custkey INTEGER NOT NULL REFERENCES customer,
    o_orderdate DATE NOT NULL,
    o_totalprice NUMERIC NOT NULL,
    o_orderstatus CHAR(1) NOT NULL
);
CREATE TABLE lineitem (
    l_orderkey INTEGER NOT NULL REFERENCES orders,
    l_partkey INTEGER NOT NULL REFERENCES part,
    l_suppkey INTEGER NOT NULL REFERENCES supplier,
    l_quantity NUMERIC NOT NULL,
    l_extendedprice NUMERIC NOT NULL,
    l_discount NUMERIC NOT NULL,
    l_shipdate DATE NOT NULL,
    PRIMARY KEY (l_orderkey, l_partkey)
);
"""

_LOAD_SQL = """
INSERT INTO region
SELECT key, 'REGION-' || key FROM generate_series(0, 4) AS key;

INSERT INTO nation
SELECT key, 'NATION-' || key, key %% 5 FROM generate_series(0, 24) AS key;

INSERT INTO supplier
SELECT key, 'SUPPLIER-' || key, key %% 25, round((1000 + key * 13.37)::numeric, 2)
FROM generate_series(1, %(suppliers)s) AS key;

INSERT INTO part
SELECT key, 'PART-' || key, 'MFGR-' || (key %% 5), (key %% 50) + 1,
       round((900 + key * 2.17)::numeric, 2)
FROM generate_series(1, %(parts)s) AS key;

INSERT INTO customer
SELECT key, 'CUSTOMER-' || key, key %% 25, round((-500 + key * 3.11)::numeric, 2)
FROM generate_series(1, %(customers)s) AS key;

INSERT INTO orders
SELECT key, ((key - 1) %% %(customers)s) + 1,
       DATE '2020-01-01' + ((key - 1) %% 1461),
       round((100 + key * 7.23)::numeric, 2),
    CASE WHEN key %% 3 = 0 THEN 'F' ELSE 'O' END
FROM generate_series(1, %(orders)s) AS key;

INSERT INTO lineitem
SELECT order_key, ((order_key * 5 + line_no - 1) %% %(parts)s) + 1,
       ((order_key * 5 + line_no - 1) %% %(suppliers)s) + 1,
       ((line_no %% 20) + 1)::numeric,
       round((50 + order_key * 1.31 + line_no)::numeric, 2),
       (((order_key + line_no) %% 10)::numeric / 100),
       DATE '2020-01-01' + ((order_key * 3 + line_no) %% 1461)
FROM generate_series(1, %(orders)s) AS order_row(order_key)
CROSS JOIN generate_series(1, 5) AS line_row(line_no);

CREATE INDEX idx_orders_customer ON orders (o_custkey);
CREATE INDEX idx_orders_date ON orders (o_orderdate);
CREATE INDEX idx_lineitem_part ON lineitem (l_partkey);
CREATE INDEX idx_lineitem_supplier ON lineitem (l_suppkey);
ANALYZE;
"""


def load_fixture(dsn: str, scale: int) -> None:
    if scale < 1:
        raise ValueError("scale must be at least 1")
    counts = {
        "suppliers": 100 * scale,
        "parts": 1000 * scale,
        "customers": 1500 * scale,
        "orders": 3000 * scale,
    }
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(_DDL)
        for statement in _LOAD_SQL.split(";"):
            if statement.strip():
                conn.execute(statement, counts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scale", type=int, default=1)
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
    load_fixture(args.dsn, args.scale)
    load_fixture(args.shadow_dsn, args.scale)
    print(f"Loaded scaled TPC-H fixture (scale={args.scale}) into primary and shadow databases.")


if __name__ == "__main__":
    main()