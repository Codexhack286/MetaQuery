import os

import pytest

from shop.seed import seed_db

DSN = os.getenv(
    "POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb"
)


@pytest.mark.integration
def test_seed_row_counts():
    counts = seed_db(DSN)
    assert counts["categories"] == 12
    assert counts["products"] == 120
    assert counts["customers"] == 200
    assert counts["orders"] >= 1000
    assert counts["reviews"] >= 100


@pytest.mark.integration
def test_seed_deterministic_names():
    import psycopg

    seed_db(DSN)
    with psycopg.connect(DSN) as conn:
        name1 = conn.execute(
            "SELECT metadata->>'name' FROM products WHERE product_id = 1"
        ).fetchone()[0]
    seed_db(DSN)
    with psycopg.connect(DSN) as conn:
        name2 = conn.execute(
            "SELECT metadata->>'name' FROM products WHERE product_id = 1"
        ).fetchone()[0]
    assert name1 == name2 and name1 is not None
