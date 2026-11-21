from fastapi.testclient import TestClient

from shop.app import create_app


def test_dashboard_and_shop_home_are_accessible():
    client = TestClient(create_app())
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert "Research overview" in dashboard.text
    for path in ("/shop", "/products", "/analytics", "/optimize"):
        assert f'href="{path}"' in dashboard.text
    shop = client.get("/shop")
    assert shop.status_code == 200
    assert "Explore Catalog" in shop.text


def test_architecture_and_schema_are_readable_without_database():
    client = TestClient(create_app())
    architecture = client.get("/architecture")
    assert architecture.status_code == 200
    assert "shadow validation" in architecture.text.lower()
    assert "telemetry" in architecture.text.lower()
    schema = client.get("/schema")
    assert schema.status_code == 200
    for name in ("customers", "addresses", "categories", "suppliers", "products",
                 "warehouses", "inventory", "orders", "order_items", "payments", "reviews"):
        assert name in schema.text
    assert "shipping_address_id" in schema.text


def test_research_evidence_explains_candidate_and_workload_limits():
    response = TestClient(create_app()).get("/research")
    assert response.status_code == 200
    for text in ("candidate", "15c", "44.5%", "26c", "0 promotions", "31.0", "limitations"):
        assert text.lower() in response.text.lower()
    assert "docs/job-proof-of-concept-paper.md" in response.text


def test_navigation_has_accessible_mobile_toggle_and_research_links():
    response = TestClient(create_app()).get("/")
    assert 'aria-expanded="false"' in response.text
    assert 'aria-controls="primary-navigation"' in response.text
    for path in ("/architecture", "/schema", "/research"):
        assert f'href="{path}"' in response.text


def test_paper_report_is_available_from_a_fixed_route():
    client = TestClient(create_app())
    assert 'href="/research/paper"' in client.get("/research").text
    response = client.get("/research/paper")
    assert response.status_code == 200
    assert "When Does Query-Plan Adaptation Pay for Itself?" in response.text
