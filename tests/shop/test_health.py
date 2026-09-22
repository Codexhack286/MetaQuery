from fastapi.testclient import TestClient

from shop.app import create_app


def test_healthz():
    client = TestClient(create_app())
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_home_renders():
    client = TestClient(create_app())
    r = client.get("/")
    assert r.status_code == 200
    assert "AdaptiveShop" in r.text
