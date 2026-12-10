"""
Tests for restocking API endpoints (restock orders built from demand forecasts).
"""
from datetime import datetime

import pytest

import main


@pytest.fixture(autouse=True)
def clear_restock_orders():
    """Restock orders live in a module-level list; reset it so tests stay independent."""
    main.restock_orders.clear()
    yield
    main.restock_orders.clear()


@pytest.fixture
def forecasts_by_sku(client):
    """Demand forecasts keyed by SKU, used to compute expected totals."""
    return {f["item_sku"]: f for f in client.get("/api/demand").json()}


class TestDemandCostFields:
    """The demand forecast now carries the pricing data restocking relies on."""

    def test_demand_forecast_cost_fields_types(self, client):
        """Test that every forecast has a positive unit_cost and lead_time_days."""
        data = client.get("/api/demand").json()
        assert len(data) > 0

        for forecast in data:
            assert isinstance(forecast["unit_cost"], (int, float))
            assert isinstance(forecast["lead_time_days"], int)
            assert forecast["unit_cost"] > 0
            assert forecast["lead_time_days"] > 0


class TestRestockOrderEndpoints:
    """Test suite for /api/restock-orders."""

    def test_get_all_restock_orders_empty(self, client):
        """Test that no restock orders exist before any are submitted."""
        response = client.get("/api/restock-orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_restock_order(self, client, forecasts_by_sku):
        """Test submitting a valid restock order."""
        payload = {
            "budget": 100000,
            "items": [
                {"sku": "WDG-001", "quantity": 150},
                {"sku": "GSK-203", "quantity": 100},
            ],
        }
        response = client.post("/api/restock-orders", json=payload)
        assert response.status_code == 201

        order = response.json()
        for field in ["id", "order_number", "items", "total_cost", "budget",
                      "status", "submitted_date", "lead_time_days", "expected_delivery"]:
            assert field in order
        assert order["status"] == "Submitted"
        assert order["order_number"].startswith("RST-")
        assert len(order["items"]) == 2

    def test_restock_order_total_cost_calculation(self, client, forecasts_by_sku):
        """Test that line totals and order total use server-side unit costs."""
        payload = {"budget": 100000, "items": [
            {"sku": "WDG-001", "quantity": 10},
            {"sku": "FLT-405", "quantity": 20},
        ]}
        order = client.post("/api/restock-orders", json=payload).json()

        for item in order["items"]:
            expected_cost = forecasts_by_sku[item["sku"]]["unit_cost"]
            assert item["unit_cost"] == expected_cost
            assert abs(item["line_total"] - item["quantity"] * expected_cost) < 0.01

        expected_total = sum(i["line_total"] for i in order["items"])
        assert abs(order["total_cost"] - expected_total) < 0.01

    def test_restock_order_ignores_client_prices(self, client, forecasts_by_sku):
        """Test that extra price fields sent by the client cannot lower the total."""
        payload = {"budget": 100000, "items": [
            {"sku": "MTR-304", "quantity": 5, "unit_cost": 0.01},
        ]}
        order = client.post("/api/restock-orders", json=payload).json()
        assert order["items"][0]["unit_cost"] == forecasts_by_sku["MTR-304"]["unit_cost"]

    def test_restock_order_lead_time_calculation(self, client, forecasts_by_sku):
        """Test that order lead time is the slowest item and drives expected delivery."""
        skus = ["FLT-405", "MTR-304", "GSK-203"]
        payload = {"budget": 100000, "items": [{"sku": s, "quantity": 1} for s in skus]}
        order = client.post("/api/restock-orders", json=payload).json()

        expected_lead = max(forecasts_by_sku[s]["lead_time_days"] for s in skus)
        assert order["lead_time_days"] == expected_lead

        submitted = datetime.fromisoformat(order["submitted_date"])
        expected = datetime.fromisoformat(order["expected_delivery"])
        assert (expected - submitted).days == expected_lead

    def test_get_restock_orders_after_create(self, client):
        """Test that submitted orders are listed newest first."""
        first = client.post("/api/restock-orders", json={
            "budget": 10000, "items": [{"sku": "WDG-001", "quantity": 1}]}).json()
        second = client.post("/api/restock-orders", json={
            "budget": 10000, "items": [{"sku": "GSK-203", "quantity": 1}]}).json()

        data = client.get("/api/restock-orders").json()
        assert [o["id"] for o in data] == [second["id"], first["id"]]
        assert first["order_number"] != second["order_number"]

    def test_create_restock_order_over_budget(self, client):
        """Test that an order costing more than the budget is rejected."""
        response = client.post("/api/restock-orders", json={
            "budget": 100, "items": [{"sku": "MTR-304", "quantity": 10}]})
        assert response.status_code == 400
        assert "budget" in response.json()["detail"].lower()
        assert client.get("/api/restock-orders").json() == []

    def test_create_restock_order_unknown_sku(self, client):
        """Test that a SKU not in the demand forecast is rejected."""
        response = client.post("/api/restock-orders", json={
            "budget": 10000, "items": [{"sku": "NOPE-999", "quantity": 1}]})
        assert response.status_code == 400
        assert "unknown sku" in response.json()["detail"].lower()

    @pytest.mark.parametrize("quantity", [0, -5])
    def test_create_restock_order_non_positive_quantity(self, client, quantity):
        """Test that zero or negative quantities are rejected."""
        response = client.post("/api/restock-orders", json={
            "budget": 10000, "items": [{"sku": "WDG-001", "quantity": quantity}]})
        assert response.status_code == 400
        assert "quantity" in response.json()["detail"].lower()

    def test_create_restock_order_empty_items(self, client):
        """Test that an order with no items is rejected."""
        response = client.post("/api/restock-orders", json={"budget": 10000, "items": []})
        assert response.status_code == 400

    def test_create_restock_order_invalid_payload(self, client):
        """Test that a malformed payload fails Pydantic validation."""
        response = client.post("/api/restock-orders", json={"items": "not-a-list"})
        assert response.status_code == 422
