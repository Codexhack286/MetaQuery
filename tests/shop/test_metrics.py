"""Tests for GET /metrics and shop_* counters (delta-based: registry is global)."""
from __future__ import annotations

import os
import re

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


def _counter(text: str, name: str, labels: str = "") -> float:
    pattern = re.compile(rf"^{re.escape(name)}{re.escape(labels)}\s+([0-9.eE+-]+)$", re.M)
    matches = pattern.findall(text)
    return sum(float(m) for m in matches)


@pytest.mark.integration
def test_metrics_endpoint_exposes_shop_counters():
    with TestClient(create_app()) as client:
        r = client.get("/metrics")
        assert r.status_code == 200
        assert "shop_http_requests_total" in r.text
        assert "shop_orders_placed_total" in r.text


@pytest.mark.integration
def test_successful_checkout_increments_orders_counter():
    with TestClient(create_app()) as client:
        before = _counter(client.get("/metrics").text, "shop_orders_placed_total")
        client.post("/cart/add", data={"product_id": 1, "qty": 1})
        r = client.post("/checkout", data={"customer_id": 1, "address_id": 1})
        assert r.status_code == 200
        after = _counter(client.get("/metrics").text, "shop_orders_placed_total")
        assert after == before + 1


@pytest.mark.integration
def test_failed_checkout_increments_failures_counter():
    with TestClient(create_app()) as client:
        before = _counter(
            client.get("/metrics").text,
            "shop_checkout_failures_total",
            '{reason="insufficient_stock"}',
        )
        client.post("/cart/add", data={"product_id": 1, "qty": 999999})
        r = client.post("/checkout", data={"customer_id": 1, "address_id": 1})
        assert r.status_code == 400
        after = _counter(
            client.get("/metrics").text,
            "shop_checkout_failures_total",
            '{reason="insufficient_stock"}',
        )
        assert after == before + 1
