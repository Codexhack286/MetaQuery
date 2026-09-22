import os

import pytest
from fastapi.testclient import TestClient

from shop.app import create_app
from shop.seed import seed_db

DSN = os.getenv("POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb")


@pytest.fixture(scope="module", autouse=True)
def seeded():
    seed_db(DSN)


@pytest.mark.integration
def test_checkout_roundtrip():
    with TestClient(create_app()) as client:
        assert client.post("/cart/add", data={"product_id": 1, "qty": 1}).status_code in (200, 303)
        r = client.post("/checkout", data={"customer_id": 1, "address_id": 1})
        assert r.status_code == 200
        assert "Order" in r.text


@pytest.mark.integration
def test_checkout_insufficient_stock_rolls_back():
    import psycopg

    with psycopg.connect(DSN, autocommit=True) as conn:
        before_orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        before_items = conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0]
        stock = conn.execute("SELECT SUM(stock_quantity) FROM inventory WHERE product_id = 2").fetchone()[0]
    with TestClient(create_app()) as client:
        client.post("/cart/add", data={"product_id": 2, "qty": int(stock) + 100})
        r = client.post("/checkout", data={"customer_id": 1, "address_id": 1})
        assert r.status_code == 400
    with psycopg.connect(DSN, autocommit=True) as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == before_orders
        assert conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0] == before_items


@pytest.mark.integration
def test_two_sequential_clients_no_hang():
    with TestClient(create_app()) as c1:
        assert c1.get("/products").status_code == 200
    with TestClient(create_app()) as c2:
        assert c2.get("/products").status_code == 200
