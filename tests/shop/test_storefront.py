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
def test_product_grid():
    with TestClient(create_app()) as client:
        r = client.get("/products")
        assert r.status_code == 200
        assert "Nova" in r.text or "Aero" in r.text


@pytest.mark.integration
def test_product_search_filters():
    with TestClient(create_app()) as client:
        r = client.get("/products", params={"q": "ZZZ_NO_SUCH_PRODUCT"})
        assert r.status_code == 200
        assert "Nova" not in r.text


@pytest.mark.integration
def test_product_detail_404():
    with TestClient(create_app()) as client:
        assert client.get("/products/99999").status_code == 404
