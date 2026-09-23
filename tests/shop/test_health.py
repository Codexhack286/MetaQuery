from fastapi.testclient import TestClient

from shop.app import create_app


def test_healthz():
    with TestClient(create_app()) as client:
        r = client.get("/healthz")
        assert r.status_code == 200
        assert r.json() == {"status": "ok"}


def test_home_renders():
    with TestClient(create_app()) as client:
        r = client.get("/")
        assert r.status_code == 200
        assert "AdaptiveShop" in r.text
