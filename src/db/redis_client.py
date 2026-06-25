"""Redis connection and utilities.

Implements three Redis patterns used by the assignment:
- Shopping cart sessions (Hash with TTL)
- Rate limiting (String counters with TTL, fixed-window)
- Hot products list (Sorted Set)
"""

import json
import time
from decimal import Decimal
from typing import Any

import redis

from src.config import CACHE_TTL, CART_TTL, REDIS_CONFIG


class RedisClient:
    def __init__(self):
        self.client = redis.Redis(**REDIS_CONFIG)

    # ====================== GENERIC JSON CACHE ======================

    def get_json(self, key: str) -> Any | None:
        """Get JSON data from Redis."""
        data = self.client.get(key)
        return json.loads(data) if data else None

    def set_json(self, key: str, value: Any, ttl: int = CACHE_TTL) -> bool:
        """Set JSON data in Redis with TTL. Supports Decimal."""

        def default_serializer(obj):
            if isinstance(obj, Decimal):
                return float(obj)
            raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

        return self.client.set(key, json.dumps(value, default=default_serializer), ex=ttl)

    # ====================== SHOPPING CART (Hash + TTL) ======================

    def add_to_cart(self, user_id: str, product_id: str, quantity: int):
        """Increase quantity of a product in the cart (relative add)."""
        cart_key = f"cart:{user_id}"
        self.client.hincrby(cart_key, product_id, quantity)
        self.client.expire(cart_key, CART_TTL)

    def set_cart_item(self, user_id: str, product_id: str, quantity: int):
        """Set the absolute quantity of a product in the cart."""
        cart_key = f"cart:{user_id}"
        if quantity <= 0:
            self.client.hdel(cart_key, product_id)
        else:
            self.client.hset(cart_key, product_id, quantity)
            self.client.expire(cart_key, CART_TTL)

    def get_cart(self, user_id: str) -> dict[str, int]:
        """Return {product_id: quantity} with quantities cast to int."""
        cart_key = f"cart:{user_id}"
        raw = self.client.hgetall(cart_key)
        return {pid: int(qty) for pid, qty in raw.items()}

    def remove_from_cart(self, user_id: str, product_id: str):
        cart_key = f"cart:{user_id}"
        self.client.hdel(cart_key, product_id)

    def clear_cart(self, user_id: str):
        cart_key = f"cart:{user_id}"
        self.client.delete(cart_key)

    def cart_ttl(self, user_id: str) -> int:
        """Seconds remaining before the cart expires (-1 if no TTL, -2 if missing)."""
        return self.client.ttl(f"cart:{user_id}")

    # ====================== RATE LIMITING (fixed window) ======================

    def rate_limit_check(self, user_id: str, endpoint: str, limit: int = 100, window: int = 60) -> bool:
        """
        Fixed-window rate limiter.

        The TTL is set only when the counter is first created for the
        current window, so the window has a fixed end time instead of
        sliding forward on every request (which would let a steady stream
        of requests keep a user blocked indefinitely without ever resetting).
        """
        key = f"rate_limit:{user_id}:{endpoint}"

        pipe = self.client.pipeline()
        pipe.incr(key)
        pipe.ttl(key)
        count, ttl = pipe.execute()

        if ttl == -1:
            self.client.expire(key, window)

        return count <= limit

    def rate_limit_remaining(self, user_id: str, endpoint: str, limit: int = 100) -> int:
        """How many requests are left in the current window."""
        key = f"rate_limit:{user_id}:{endpoint}"
        current = self.client.get(key)
        used = int(current) if current else 0
        return max(0, limit - used)

    # ====================== HOT PRODUCTS (Sorted Set) ======================

    def record_product_view(self, product_id: str, day: str | None = None):
        """Increment a product's score in today's hot-products sorted set."""
        day = day or time.strftime("%Y-%m-%d")
        key = f"hot_products:{day}"
        self.client.zincrby(key, 1, product_id)
        self.client.expire(key, 7 * 86400)  # keep daily leaderboards for a week

    def get_hot_products(self, limit: int = 10, day: str | None = None) -> list[tuple[str, int]]:
        """Return [(product_id, view_count), ...] ordered by popularity, descending."""
        day = day or time.strftime("%Y-%m-%d")
        key = f"hot_products:{day}"
        results = self.client.zrevrange(key, 0, limit - 1, withscores=True)
        return [(pid, int(score)) for pid, score in results]


# Singleton instance
redis_client = RedisClient()
