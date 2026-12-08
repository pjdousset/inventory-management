"""
Tests for restocking API endpoints.
"""
import pytest


class TestRestockingRecommendations:
    """Test suite for the restocking recommendation endpoint."""

    def test_zero_budget_recommends_nothing(self, client):
        """A zero budget affords no items."""
        response = client.get("/api/restocking/recommendations?budget=0")
        assert response.status_code == 200

        data = response.json()
        assert data["items"] == []
        assert data["total_cost"] == 0
        assert data["max_budget"] > 0

    def test_recommendation_structure(self, client):
        """Test that recommended items carry the fields the UI needs."""
        data = client.get("/api/restocking/recommendations?budget=100000").json()
        assert len(data["items"]) > 0

        for item in data["items"]:
            assert isinstance(item["quantity"], int)
            assert item["quantity"] > 0
            assert item["unit_cost"] > 0
            assert item["lead_time_days"] > 0
            assert abs(item["line_cost"] - item["quantity"] * item["unit_cost"]) < 0.01

    @pytest.mark.parametrize("budget", [500, 1000, 5000, 10000, 20000])
    def test_total_never_exceeds_budget(self, client, budget):
        """Test that the recommended total stays within the budget."""
        data = client.get(f"/api/restocking/recommendations?budget={budget}").json()

        assert data["total_cost"] <= budget
        assert abs(data["total_cost"] - sum(i["line_cost"] for i in data["items"])) < 0.01
        assert abs(data["remaining"] - (budget - data["total_cost"])) < 0.01

    def test_budget_covering_all_shortfalls_recommends_all(self, client):
        """Test that a budget of max_budget covers every shortfall."""
        max_budget = client.get("/api/restocking/recommendations?budget=0").json()["max_budget"]
        data = client.get(f"/api/restocking/recommendations?budget={max_budget}").json()

        assert abs(data["total_cost"] - max_budget) < 0.01
        # Every demand item with forecast above stock is covered in full
        demand = {d["item_sku"]: d for d in client.get("/api/demand").json()}
        for item in data["items"]:
            d = demand[item["sku"]]
            assert item["quantity"] == d["forecasted_demand"] - d["quantity_on_hand"]

    def test_items_ordered_by_shortfall(self, client):
        """Test that the largest shortfalls are filled first."""
        data = client.get("/api/restocking/recommendations?budget=100000").json()
        quantities = [i["quantity"] for i in data["items"]]
        assert quantities == sorted(quantities, reverse=True)

    def test_negative_budget_rejected(self, client):
        """Test that a negative budget returns 400."""
        response = client.get("/api/restocking/recommendations?budget=-1")
        assert response.status_code == 400
        assert "detail" in response.json()


class TestRestockingOrders:
    """Test suite for submitting and listing restocking orders."""

    def _order_payload(self, client, budget=10000):
        items = client.get(f"/api/restocking/recommendations?budget={budget}").json()["items"]
        return {"budget": budget, "items": items}

    def test_no_orders_initially(self, client):
        """Test that the order list starts empty."""
        response = client.get("/api/restocking-orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_place_order(self, client):
        """Test submitting an order returns lead time and expected delivery."""
        payload = self._order_payload(client)
        response = client.post("/api/restocking-orders", json=payload)
        assert response.status_code == 200

        order = response.json()
        assert order["order_number"].startswith("RST-")
        assert order["status"] == "Submitted"
        assert order["total_cost"] <= payload["budget"]
        assert order["lead_time_days"] == max(i["lead_time_days"] for i in order["items"])
        assert "T" in order["expected_delivery"]

    def test_placed_order_is_listed_newest_first(self, client):
        """Test that submitted orders appear in the list, newest first."""
        first = client.post("/api/restocking-orders", json=self._order_payload(client)).json()
        second = client.post("/api/restocking-orders", json=self._order_payload(client, 5000)).json()

        listed = client.get("/api/restocking-orders").json()
        assert [o["id"] for o in listed] == [second["id"], first["id"]]

    def test_server_prices_items(self, client):
        """Test that a client-supplied unit cost is ignored."""
        payload = self._order_payload(client)
        real_total = sum(i["line_cost"] for i in payload["items"])
        for item in payload["items"]:
            item["unit_cost"] = 0.01

        order = client.post("/api/restocking-orders", json=payload).json()
        assert abs(order["total_cost"] - real_total) < 0.01

    def test_empty_order_rejected(self, client):
        """Test that an order with no items returns 400."""
        response = client.post("/api/restocking-orders", json={"budget": 1000, "items": []})
        assert response.status_code == 400

    def test_over_budget_order_rejected(self, client):
        """Test that an order costing more than its budget returns 400."""
        payload = self._order_payload(client)
        payload["budget"] = 1
        response = client.post("/api/restocking-orders", json=payload)
        assert response.status_code == 400
        assert "budget" in response.json()["detail"].lower()
        assert client.get("/api/restocking-orders").json() == []

    def test_unknown_sku_rejected(self, client):
        """Test that an unknown SKU returns 400."""
        payload = {"budget": 1000, "items": [
            {"sku": "NOPE-000", "name": "x", "quantity": 1, "unit_cost": 1}]}
        assert client.post("/api/restocking-orders", json=payload).status_code == 400

    def test_nonpositive_quantity_rejected(self, client):
        """Test that zero or negative quantities return 400."""
        payload = self._order_payload(client)
        payload["items"][0]["quantity"] = 0
        assert client.post("/api/restocking-orders", json=payload).status_code == 400
