"""Deterministic AdaptiveShop seed data — truncate-and-load primary + shadow."""

from __future__ import annotations

import os
import random

import psycopg

TABLES_IN_ORDER = [
    "payments",
    "reviews",
    "order_items",
    "orders",
    "inventory",
    "products",
    "addresses",
    "customers",
    "warehouses",
    "categories",
    "suppliers",
]
ADJECTIVES = [
    "Nova",
    "Aero",
    "Lumen",
    "Vertex",
    "Pulse",
    "Onyx",
    "Zephyr",
    "Cobalt",
    "Ember",
    "Drift",
    "Halcyon",
    "Quasar",
]
NOUNS = [
    "Mug",
    "Lamp",
    "Chair",
    "Keyboard",
    "Backpack",
    "Bottle",
    "Speaker",
    "Watch",
    "Desk",
    "Plant Pot",
]


def seed_db(dsn: str, rng_seed: int = 42) -> dict[str, int]:
    rng = random.Random(rng_seed)
    counts: dict[str, int] = {}
    with psycopg.connect(dsn, autocommit=True) as conn:
        from benchmarks.adaptiveshop.setup import load_schema

        # Shop table names collide with other fixtures sharing this DB
        # (e.g. TPC-H `orders` with o_orderkey columns). CREATE TABLE IF NOT
        # EXISTS cannot repair a mismatched table, so drop shop-owned tables
        # first; load_schema then recreates the true shop schema. NOTE: this
        # removes TPC-H `orders`/`lineitem` linkage on this DB (reloadable via
        # `uv run python -m benchmarks.tpch.setup --scale 10`); other fixtures
        # use prefixed names (crossover_orders, mis_orders, scan_orders) and
        # are untouched.
        conn.execute(
            "DROP TABLE IF EXISTS "
            "payments, reviews, order_items, orders, inventory, products, "
            "addresses, customers, warehouses, categories, suppliers CASCADE"
        )
        load_schema(dsn)
        for t in TABLES_IN_ORDER:
            conn.execute(f"TRUNCATE {t} RESTART IDENTITY CASCADE")
        cats = [
            "Electronics",
            "Home",
            "Kitchen",
            "Books",
            "Sports",
            "Toys",
            "Garden",
            "Clothing",
            "Beauty",
            "Grocery",
            "Office",
            "Pets",
        ]
        for c in cats:
            conn.execute("INSERT INTO categories (name) VALUES (%s)", (c,))
        counts["categories"] = 12
        sups = [
            "Acme Corp",
            "Globex",
            "Initech",
            "Umbrella",
            "Hooli",
            "Stark Goods",
            "Wayne Supply",
            "Gekko Traders",
        ]
        for s in sups:
            conn.execute("INSERT INTO suppliers (name) VALUES (%s)", (s,))
        counts["suppliers"] = 8
        for i in range(1, 121):
            name = f"{rng.choice(ADJECTIVES)} {rng.choice(NOUNS)} {i}"
            conn.execute(
                "INSERT INTO products (category_id, supplier_id, price, metadata) VALUES (%s, %s, %s, %s)",
                (
                    (i - 1) % 12 + 1,
                    (i - 1) % 8 + 1,
                    round(rng.uniform(5, 500), 2),
                    f'{{"name": "{name}", "sku": "SKU-{i:04d}"}}',
                ),
            )
        counts["products"] = 120
        for w in ["Mumbai", "Delhi", "Bengaluru"]:
            conn.execute("INSERT INTO warehouses (location) VALUES (%s)", (w,))
        counts["warehouses"] = 3
        for i in range(1, 201):
            conn.execute(
                "INSERT INTO customers (email, name) VALUES (%s, %s)",
                (f"customer{i}@example.com", f"Customer {i}"),
            )
            conn.execute(
                "INSERT INTO addresses (customer_id, city) VALUES (%s, %s)",
                (i, rng.choice(["Mumbai", "Delhi", "Bengaluru", "Chennai", "Pune"])),
            )
        counts["customers"] = 200
        counts["addresses"] = 200
        for p in range(1, 121):
            conn.execute(
                "INSERT INTO inventory (warehouse_id, product_id, stock_quantity) VALUES (%s, %s, %s)",
                ((p - 1) % 3 + 1, p, rng.randint(20, 200)),
            )
        counts["inventory"] = 120
        order_id = 0
        review_count = 0
        for c in range(1, 201):
            for _ in range(rng.randint(3, 10)):
                addr = conn.execute(
                    "SELECT address_id FROM addresses WHERE customer_id = %s LIMIT 1", (c,)
                ).fetchone()[0]
                cur = conn.execute(
                    "INSERT INTO orders (customer_id, shipping_address_id, total_amount) VALUES (%s, %s, 0) RETURNING order_id",
                    (c, addr),
                )
                oid = cur.fetchone()[0]
                order_id += 1
                total = 0.0
                for _ in range(rng.randint(1, 4)):
                    p = rng.randint(1, 120)
                    q = rng.randint(1, 3)
                    price = conn.execute(
                        "SELECT price FROM products WHERE product_id = %s", (p,)
                    ).fetchone()[0]
                    try:
                        conn.execute(
                            "INSERT INTO order_items (order_id, product_id, quantity) VALUES (%s, %s, %s)",
                            (oid, p, q),
                        )
                    except psycopg.errors.UniqueViolation:
                        continue
                    total += float(price) * q
                conn.execute(
                    "UPDATE orders SET total_amount = %s WHERE order_id = %s",
                    (round(total, 2), oid),
                )
                conn.execute(
                    "INSERT INTO payments (order_id, amount) VALUES (%s, %s)",
                    (oid, round(total, 2)),
                )
                if rng.random() < 0.3:
                    rp = rng.randint(1, 120)
                    conn.execute(
                        "INSERT INTO reviews (customer_id, product_id, rating) VALUES (%s, %s, %s)",
                        (c, rp, rng.randint(1, 5)),
                    )
                    review_count += 1
        counts["orders"] = order_id
        counts["reviews"] = review_count
        counts["order_items"] = conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0]
        counts["payments"] = conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
    return counts


def main() -> None:
    primary = os.getenv(
        "POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb"
    )
    shadow = os.getenv(
        "SHADOW_POSTGRES_DSN",
        "postgresql://adaptivedb:adaptivedb_secret@localhost:5433/adaptivedb_shadow",
    )
    print("Seeding primary:", seed_db(primary))
    print("Seeding shadow:", seed_db(shadow))


if __name__ == "__main__":
    main()
