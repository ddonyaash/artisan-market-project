"""Integration tests for core flows.

These tests exercise the real singletons (search_service, cart_service,
recommendation_service) and therefore require the full docker-compose
stack (PostgreSQL, Redis, MongoDB, Neo4j) to be up and loaded.
"""

import pytest

from src.services.cart_service import cart_service
from src.services.search_service import search_service


@pytest.mark.integration
class TestIntegration:
    def setup_method(self):
        self.search_service = search_service
        self.cart_service = cart_service
        self.user_id = "U001"
        self.product_id = "P001"

    def test_search_and_cart_flow(self):
        """Test basic search + add to cart flow."""
        # Search
        results = self.search_service.semantic_search("wooden", top_k=3)
        assert isinstance(results, list)

        # Add to cart
        self.cart_service.add_item(self.user_id, self.product_id, quantity=2)
        cart = self.cart_service.get_cart(self.user_id)
        assert isinstance(cart, dict)
        assert "items" in cart and "summary" in cart

        # Cleanup
        self.cart_service.clear_cart(self.user_id)

    def test_recommendation_flow(self):
        """Basic recommendation flow test."""
        from src.services.recommendation_service import recommendation_service
        results = recommendation_service.get_also_bought(self.product_id, limit=3)
        assert isinstance(results, list)
