"""Tests for CartService.

Uses fakeredis for the cart storage and a mocked PostgreSQL cursor/
transaction, so no live infrastructure is required.
"""

from unittest.mock import MagicMock

import fakeredis
import pytest

from src.db.redis_client import RedisClient
from src.services.cart_service import CartError, CartService


class TestCartService:
    def setup_method(self):
        self.service = CartService()
        # Swap in a fake Redis so cart state is real (Hash + TTL semantics)
        # but doesn't need a live server.
        self.service.redis = RedisClient()
        self.service.redis.client = fakeredis.FakeRedis(decode_responses=True)
        self.service.db = MagicMock()
        self.user_id = "U001"

    # ---------------- basic operations ----------------

    def test_add_item(self):
        self.service.add_item(self.user_id, "P001", 2)
        raw = self.service.redis.get_cart(self.user_id)
        assert raw == {"P001": 2}

    def test_add_item_rejects_non_positive_quantity(self):
        with pytest.raises(CartError):
            self.service.add_item(self.user_id, "P001", 0)

    def test_remove_item(self):
        self.service.add_item(self.user_id, "P001", 1)
        self.service.add_item(self.user_id, "P002", 1)
        self.service.remove_item(self.user_id, "P001")
        assert self.service.redis.get_cart(self.user_id) == {"P002": 1}

    def test_update_quantity(self):
        self.service.add_item(self.user_id, "P001", 1)
        self.service.update_quantity(self.user_id, "P001", 9)
        assert self.service.redis.get_cart(self.user_id) == {"P001": 9}

    def test_clear_cart(self):
        self.service.add_item(self.user_id, "P001", 1)
        self.service.clear_cart(self.user_id)
        assert self.service.redis.get_cart(self.user_id) == {}

    def test_backward_compatible_aliases(self):
        """add_to_cart/remove_from_cart must keep working for old callers."""
        self.service.add_to_cart(self.user_id, "P001", 2)
        assert self.service.redis.get_cart(self.user_id) == {"P001": 2}
        self.service.remove_from_cart(self.user_id, "P001")
        assert self.service.redis.get_cart(self.user_id) == {}

    # ---------------- get_cart / get_cart_total ----------------

    def _mock_products(self, rows):
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = rows
        self.service.db.get_cursor.return_value.__enter__.return_value = mock_cursor
        return mock_cursor

    def test_get_cart_empty(self):
        cart = self.service.get_cart(self.user_id)
        assert cart["items"] == []
        assert cart["summary"]["total_price"] == 0.0
        assert cart["summary"]["item_count"] == 0

    def test_get_cart_enriches_with_product_details(self):
        self.service.add_item(self.user_id, "P001", 2)
        self.service.add_item(self.user_id, "P002", 1)
        self._mock_products([
            {"id": "P001", "name": "Bowl", "price": 10.0},
            {"id": "P002", "name": "Mug", "price": 5.5},
        ])

        cart = self.service.get_cart(self.user_id)

        assert cart["summary"]["total_items"] == 3
        assert cart["summary"]["total_price"] == 25.5
        names = {item["product_id"]: item["name"] for item in cart["items"]}
        assert names == {"P001": "Bowl", "P002": "Mug"}

    def test_get_cart_total_handles_string_quantities_from_redis(self):
        """
        Regression test for the original bug: Redis (decode_responses=True)
        returns hash values as strings, so `price * quantity` used to raise
        a TypeError that was silently swallowed, making get_cart_total
        always return 0.0. It must now return the real total.
        """
        self.service.add_item(self.user_id, "P001", 2)
        self._mock_products([{"id": "P001", "name": "Bowl", "price": 10.0}])

        total = self.service.get_cart_total(self.user_id)

        assert total == 20.0

    def test_get_cart_total_empty_cart_is_zero(self):
        assert self.service.get_cart_total(self.user_id) == 0.0

    # ---------------- convert_cart_to_order ----------------

    def test_convert_cart_to_order_empty_cart_raises(self):
        with pytest.raises(CartError):
            self.service.convert_cart_to_order(self.user_id)

    def test_convert_cart_to_order_success(self):
        self.service.add_item(self.user_id, "P001", 2)
        self.service.add_item(self.user_id, "P002", 1)

        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            {"id": "P001", "name": "Bowl", "price": 10.0, "stock": 5},
            {"id": "P002", "name": "Mug", "price": 5.5, "stock": 9},
        ]
        self.service.db.transaction.return_value.__enter__.return_value = mock_cursor

        order = self.service.convert_cart_to_order(self.user_id)

        assert order["user_id"] == self.user_id
        assert order["total_amount"] == 25.5
        assert order["order_id"].startswith("ORD-")
        assert len(order["items"]) == 2
        # Cart must be cleared only after a successful checkout.
        assert self.service.redis.get_cart(self.user_id) == {}

    def test_convert_cart_to_order_insufficient_stock_raises_and_keeps_cart(self):
        self.service.add_item(self.user_id, "P001", 5)

        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            {"id": "P001", "name": "Bowl", "price": 10.0, "stock": 1},
        ]
        self.service.db.transaction.return_value.__enter__.return_value = mock_cursor

        with pytest.raises(CartError, match="(?i)stock"):
            self.service.convert_cart_to_order(self.user_id)

        # The cart must survive a failed checkout.
        assert self.service.redis.get_cart(self.user_id) == {"P001": 5}

    def test_convert_cart_to_order_missing_product_raises(self):
        self.service.add_item(self.user_id, "P999", 1)

        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []  # product no longer exists
        self.service.db.transaction.return_value.__enter__.return_value = mock_cursor

        with pytest.raises(CartError):
            self.service.convert_cart_to_order(self.user_id)
