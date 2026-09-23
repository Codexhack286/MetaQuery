import os

import pytest
from fastapi.testclient import TestClient

from shop.app import create_app
from shop.seed import seed_db

DSN = os.getenv(
    "POSTGRES_DSN", "postgresql://adaptivedb:adaptivedb_secret@localhost:5432/adaptivedb"
)


@pytest.fixture(scope="module", autouse=True)
def seeded():
    seed_db(DSN)


@pytest.mark.integration
def test_duplicate_email_400():
    with TestClient(create_app()) as client:
        r = client.post("/customers", data={"email": "customer1@example.com", "name": "Dup"})
        assert r.status_code == 400
        assert "already registered" in r.text


@pytest.mark.integration
def test_bad_rating_400():
    with TestClient(create_app()) as client:
        r = client.post("/reviews", data={"customer_id": 1, "product_id": 1, "rating": 9})
        assert r.status_code == 400


@pytest.mark.integration
def test_inventory_list():
    with TestClient(create_app()) as client:
        r = client.get("/inventory")
        assert r.status_code == 200
        assert "Mumbai" in r.text or "Delhi" in r.text
