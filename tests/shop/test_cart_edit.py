"""Tests for cart quantity editing, line removal, and checkout dropdowns."""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from shop.app import create_app
from shop.seed import seed_db

DSN = os.getenv(
    "POSTGRES_DSN",
    "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb",
)


@pytest.fixture(scope="module", autouse=True)
def seeded():
    seed_db(DSN)


@pytest.mark.integration
def test_cart_update_quantity():
    with TestClient(create_app()) as client:
        client.post("/cart/add", data={"product_id": 1, "qty": 1})
        r = client.post("/cart/update", data={"product_id": 1, "qty": 4})
        assert r.status_code == 200
        assert ">4<" in r.text or "value=\"4\"" in r.text


@pytest.mark.integration
def test_cart_update_to_zero_removes_line():
    with TestClient(create_app()) as client:
        client.post("/cart/add", data={"product_id": 3, "qty": 2})
        r = client.post("/cart/update", data={"product_id": 3, "qty": 0})
        assert r.status_code == 200
        assert "/products/3" not in r.text


@pytest.mark.integration
def test_cart_remove_line():
    with TestClient(create_app()) as client:
        client.post("/cart/add", data={"product_id": 4, "qty": 1})
        r = client.post("/cart/remove", data={"product_id": 4})
        assert r.status_code == 200
        assert "/products/4" not in r.text


@pytest.mark.integration
def test_checkout_uses_dropdowns():
    with TestClient(create_app()) as client:
        r = client.get("/cart")
        assert r.status_code == 200
        assert '<select name="customer_id"' in r.text
        assert '<select name="address_id"' in r.text


@pytest.mark.integration
def test_live_search_input_present():
    with TestClient(create_app()) as client:
        r = client.get("/products")
        assert r.status_code == 200
        assert 'id="live-search"' in r.text
