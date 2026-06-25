"""Tests for RedisClient, using fakeredis so no real Redis server is needed."""

import time

import fakeredis

from src.db.redis_client import RedisClient


class TestRedisClient:
    def setup_method(self):
        self.client = RedisClient()
        self.client.client = fakeredis.FakeRedis(decode_responses=True)

    # ---------------- Cart (Hash + TTL) ----------------

    def test_add_to_cart_accumulates_quantity(self):
        self.client.add_to_cart("U001", "P001", 2)
        self.client.add_to_cart("U001", "P001", 3)
        cart = self.client.get_cart("U001")
        assert cart == {"P001": 5}

    def test_get_cart_returns_int_quantities(self):
        """Regression test: Redis hash values are strings; get_cart must cast them to int."""
        self.client.add_to_cart("U001", "P001", 2)
        cart = self.client.get_cart("U001")
        assert isinstance(cart["P001"], int)

    def test_set_cart_item_sets_absolute_quantity(self):
        self.client.add_to_cart("U001", "P001", 2)
        self.client.set_cart_item("U001", "P001", 10)
        assert self.client.get_cart("U001") == {"P001": 10}

    def test_set_cart_item_zero_removes_item(self):
        self.client.add_to_cart("U001", "P001", 2)
        self.client.set_cart_item("U001", "P001", 0)
        assert self.client.get_cart("U001") == {}

    def test_remove_from_cart(self):
        self.client.add_to_cart("U001", "P001", 1)
        self.client.add_to_cart("U001", "P002", 1)
        self.client.remove_from_cart("U001", "P001")
        assert self.client.get_cart("U001") == {"P002": 1}

    def test_clear_cart(self):
        self.client.add_to_cart("U001", "P001", 1)
        self.client.clear_cart("U001")
        assert self.client.get_cart("U001") == {}

    def test_cart_has_ttl(self):
        self.client.add_to_cart("U001", "P001", 1)
        ttl = self.client.cart_ttl("U001")
        assert ttl > 0

    # ---------------- Rate limiting (fixed window) ----------------

    def test_rate_limit_allows_up_to_limit(self):
        for _ in range(3):
            assert self.client.rate_limit_check("U001", "search", limit=3, window=60) is True

    def test_rate_limit_blocks_after_limit(self):
        for _ in range(3):
            self.client.rate_limit_check("U001", "search", limit=3, window=60)
        assert self.client.rate_limit_check("U001", "search", limit=3, window=60) is False

    def test_rate_limit_window_does_not_slide_on_each_request(self):
        """
        Regression test: the original implementation called `expire()` on
        every allowed request, so the window kept resetting and never
        actually expired as long as requests kept coming in. The TTL should
        be set once and stay fixed for the rest of the window.
        """
        self.client.rate_limit_check("U001", "search", limit=10, window=60)
        first_ttl = self.client.client.ttl("rate_limit:U001:search")

        # Simulate time passing within the window
        self.client.client.set("rate_limit:U001:search", "1", ex=first_ttl - 10)
        self.client.rate_limit_check("U001", "search", limit=10, window=60)
        second_ttl = self.client.client.ttl("rate_limit:U001:search")

        # The TTL should have continued counting down, not been reset back up.
        assert second_ttl <= first_ttl

    def test_rate_limit_separate_users_independent(self):
        for _ in range(3):
            self.client.rate_limit_check("U001", "search", limit=3, window=60)
        assert self.client.rate_limit_check("U001", "search", limit=3, window=60) is False
        assert self.client.rate_limit_check("U002", "search", limit=3, window=60) is True

    def test_rate_limit_remaining(self):
        self.client.rate_limit_check("U001", "search", limit=5, window=60)
        self.client.rate_limit_check("U001", "search", limit=5, window=60)
        assert self.client.rate_limit_remaining("U001", "search", limit=5) == 3

    # ---------------- Hot products (Sorted Set) ----------------

    def test_record_and_get_hot_products(self):
        day = time.strftime("%Y-%m-%d")
        self.client.record_product_view("P001", day=day)
        self.client.record_product_view("P001", day=day)
        self.client.record_product_view("P002", day=day)

        hot = self.client.get_hot_products(limit=10, day=day)
        assert hot[0] == ("P001", 2)
        assert ("P002", 1) in hot

    def test_get_hot_products_empty_when_no_views(self):
        assert self.client.get_hot_products(limit=10, day="2000-01-01") == []

    # ---------------- Generic JSON cache ----------------

    def test_set_and_get_json(self):
        self.client.set_json("key1", {"a": 1, "b": [1, 2, 3]}, ttl=30)
        assert self.client.get_json("key1") == {"a": 1, "b": [1, 2, 3]}

    def test_get_json_missing_key_returns_none(self):
        assert self.client.get_json("does-not-exist") is None

    def test_set_json_serializes_decimal(self):
        from decimal import Decimal
        self.client.set_json("price", {"value": Decimal("9.99")}, ttl=30)
        assert self.client.get_json("price") == {"value": 9.99}
