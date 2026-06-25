"""Tests for the FastAPI app (src.api.main).

All downstream services are mocked, so these tests only verify routing,
request/response shapes, and that each endpoint calls the right service
method with the right arguments -- they don't need a live database stack.
"""

from unittest.mock import patch

from fastapi.testclient import TestClient

from src.api.main import app
from src.services.cart_service import CartError

client = TestClient(app)


class TestHealthCheck:
    def test_health_check(self):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"


class TestSearchEndpoints:
    @patch("src.api.main.search_service")
    def test_search(self, mock_search):
        mock_search.full_text_search.return_value = [{"id": "P001", "name": "Bowl"}]
        response = client.get("/api/search", params={"q": "wooden bowl"})
        assert response.status_code == 200
        assert response.json()["results"][0]["id"] == "P001"
        mock_search.full_text_search.assert_called_once()

    @patch("src.api.main.search_service")
    def test_semantic_search(self, mock_search):
        mock_search.semantic_search.return_value = [{"id": "P002", "name": "Mug"}]
        response = client.get("/api/search/semantic", params={"q": "ceramics"})
        assert response.status_code == 200
        assert response.json()["results"][0]["id"] == "P002"

    @patch("src.api.main.redis_client")
    @patch("src.api.main.search_service")
    def test_similar_products(self, mock_search, mock_redis):
        mock_search.find_similar_products.return_value = [{"id": "P003"}]
        response = client.get("/api/search/similar/P001")
        assert response.status_code == 200
        assert response.json()["product_id"] == "P001"
        mock_redis.record_product_view.assert_called_once_with("P001")

    @patch("src.api.main.search_service")
    def test_cache_stats(self, mock_search):
        mock_search.get_cache_stats.return_value = {"hits": 5, "misses": 2}
        response = client.get("/api/search/cache-stats")
        assert response.status_code == 200
        assert response.json() == {"hits": 5, "misses": 2}

    @patch("src.api.main.redis_client")
    def test_hot_products(self, mock_redis):
        mock_redis.get_hot_products.return_value = [("P001", 10), ("P002", 4)]
        response = client.get("/api/products/hot")
        assert response.status_code == 200
        body = response.json()
        assert body["hot_products"][0] == {"product_id": "P001", "views": 10}


class TestCartEndpoints:
    @patch("src.api.main.cart_service")
    def test_get_cart(self, mock_cart):
        mock_cart.get_cart.return_value = {"items": [], "summary": {"total_price": 0.0}}
        response = client.get("/api/cart/U001")
        assert response.status_code == 200
        mock_cart.get_cart.assert_called_once_with("U001")

    @patch("src.api.main.cart_service")
    def test_add_to_cart_uses_add_item(self, mock_cart):
        """
        Regression test: the API used to call a non-existent
        `cart_service.add_item` is now the correct, existing method.
        """
        mock_cart.get_cart.return_value = {"items": [{"product_id": "P001"}], "summary": {}}
        response = client.post("/api/cart/U001/add", json={"product_id": "P001", "quantity": 2})
        assert response.status_code == 200
        mock_cart.add_item.assert_called_once_with("U001", "P001", 2)

    @patch("src.api.main.cart_service")
    def test_remove_from_cart_uses_remove_item(self, mock_cart):
        mock_cart.get_cart.return_value = {"items": [], "summary": {}}
        response = client.delete("/api/cart/U001/remove/P001")
        assert response.status_code == 200
        mock_cart.remove_item.assert_called_once_with("U001", "P001")

    @patch("src.api.main.cart_service")
    def test_update_cart_item_uses_update_quantity(self, mock_cart):
        mock_cart.get_cart.return_value = {"items": [], "summary": {}}
        response = client.put("/api/cart/U001/update", json={"product_id": "P001", "quantity": 5})
        assert response.status_code == 200
        mock_cart.update_quantity.assert_called_once_with("U001", "P001", 5)

    @patch("src.api.main.cart_service")
    def test_clear_cart(self, mock_cart):
        response = client.delete("/api/cart/U001/clear")
        assert response.status_code == 200
        mock_cart.clear_cart.assert_called_once_with("U001")

    @patch("src.api.main.cart_service")
    def test_checkout_success(self, mock_cart):
        mock_cart.convert_cart_to_order.return_value = {"order_id": "ORD-1", "total_amount": 25.0}
        response = client.post("/api/cart/U001/checkout")
        assert response.status_code == 200
        assert response.json()["order_id"] == "ORD-1"

    @patch("src.api.main.cart_service")
    def test_checkout_empty_cart_returns_400(self, mock_cart):
        mock_cart.convert_cart_to_order.side_effect = CartError("Cart is empty")
        response = client.post("/api/cart/U001/checkout")
        assert response.status_code == 400
        assert "empty" in response.json()["detail"].lower()


class TestContentEndpoints:
    @patch("src.api.main.content_service")
    def test_product_reviews(self, mock_content):
        mock_content.get_reviews.return_value = {
            "product_id": "P001",
            "total": 1,
            "reviews": [{"rating": 5, "content": "Great!", "comments": []}],
        }
        response = client.get("/api/products/P001/reviews")
        assert response.status_code == 200
        assert response.json()["total"] == 1
        mock_content.get_reviews.assert_called_once_with("P001", limit=10, skip=0)

    @patch("src.api.main.content_service")
    def test_product_reviews_pagination_params_forwarded(self, mock_content):
        mock_content.get_reviews.return_value = {"product_id": "P001", "total": 0, "reviews": []}
        response = client.get("/api/products/P001/reviews", params={"limit": 5, "skip": 10})
        assert response.status_code == 200
        mock_content.get_reviews.assert_called_once_with("P001", limit=5, skip=10)

    @patch("src.api.main.content_service")
    def test_product_specs_found(self, mock_content):
        mock_content.get_product_specs.return_value = {"category": "Home & Kitchen", "specs": {"material": "Wood"}}
        response = client.get("/api/products/P001/specs")
        assert response.status_code == 200
        assert response.json()["category"] == "Home & Kitchen"

    @patch("src.api.main.content_service")
    def test_product_specs_not_found_returns_404(self, mock_content):
        mock_content.get_product_specs.return_value = None
        response = client.get("/api/products/P999/specs")
        assert response.status_code == 404

    @patch("src.api.main.content_service")
    def test_seller_profile_found(self, mock_content):
        mock_content.get_seller_profile.return_value = {"name": "Acme Crafts", "portfolio": []}
        response = client.get("/api/sellers/S001/profile")
        assert response.status_code == 200
        assert response.json()["name"] == "Acme Crafts"

    @patch("src.api.main.content_service")
    def test_seller_profile_not_found_returns_404(self, mock_content):
        mock_content.get_seller_profile.return_value = None
        response = client.get("/api/sellers/S999/profile")
        assert response.status_code == 404

    @patch("src.api.main.content_service")
    def test_user_preferences_found(self, mock_content):
        mock_content.get_user_preferences.return_value = {"price_sensitivity": "budget"}
        response = client.get("/api/users/U001/preferences")
        assert response.status_code == 200
        assert response.json()["price_sensitivity"] == "budget"

    @patch("src.api.main.content_service")
    def test_user_preferences_not_found_returns_404(self, mock_content):
        mock_content.get_user_preferences.return_value = None
        response = client.get("/api/users/U999/preferences")
        assert response.status_code == 404


class TestRecommendationEndpoints:
    @patch("src.api.main.recommendation_service")
    def test_also_bought(self, mock_rec):
        mock_rec.get_also_bought.return_value = [{"id": "P002"}]
        response = client.get("/api/recommendations/also-bought/P001")
        assert response.status_code == 200
        assert response.json()["also_bought"][0]["id"] == "P002"

    @patch("src.api.main.recommendation_service")
    def test_frequently_bought_together(self, mock_rec):
        mock_rec.get_frequently_bought_together.return_value = [{"id": "P003"}]
        response = client.get("/api/recommendations/frequently-bought-together/P001")
        assert response.status_code == 200

    @patch("src.api.main.recommendation_service")
    def test_personalized(self, mock_rec):
        mock_rec.get_personalized_recommendations.return_value = [{"id": "P004"}]
        response = client.get("/api/recommendations/personalized/U001")
        assert response.status_code == 200

    @patch("src.api.main.recommendation_service")
    def test_trending(self, mock_rec):
        mock_rec.get_trending_products.return_value = [{"id": "P005"}]
        response = client.get("/api/recommendations/trending")
        assert response.status_code == 200
        assert response.json()["trending"][0]["id"] == "P005"
