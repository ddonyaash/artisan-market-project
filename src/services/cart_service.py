"""Cart Service using Redis for fast cart operations.

Implements:
- Session-based carts in Redis (Hash with TTL)
- Add / remove / update items
- Convert cart to order (transactional write into PostgreSQL)
- Cart expiration (24-hour TTL, handled by RedisClient)
"""

import uuid
from datetime import datetime
from typing import Any

from src.db.postgres_client import db
from src.db.redis_client import redis_client


class CartError(Exception):
    """Raised for cart/checkout problems that the caller should see (e.g. empty cart, no stock)."""


class CartService:
    def __init__(self):
        self.redis = redis_client
        self.db = db

    # ====================== BASIC CART OPERATIONS ======================

    def add_item(self, user_id: str, product_id: str, quantity: int = 1) -> dict[str, int]:
        """Add or increase the quantity of a product in the user's cart."""
        if quantity <= 0:
            raise CartError("Quantity must be positive")
        self.redis.add_to_cart(user_id, product_id, quantity)
        return self.redis.get_cart(user_id)

    def remove_item(self, user_id: str, product_id: str) -> dict[str, int]:
        """Remove a product entirely from the user's cart."""
        self.redis.remove_from_cart(user_id, product_id)
        return self.redis.get_cart(user_id)

    def update_quantity(self, user_id: str, product_id: str, quantity: int) -> dict[str, int]:
        """Set the absolute quantity of a product in the cart (removes it if quantity <= 0)."""
        self.redis.set_cart_item(user_id, product_id, quantity)
        return self.redis.get_cart(user_id)

    def clear_cart(self, user_id: str):
        """Clear the entire cart for a user."""
        self.redis.clear_cart(user_id)

    # Backward-compatible aliases (kept so existing callers/tests keep working)
    def add_to_cart(self, user_id: str, product_id: str, quantity: int = 1) -> dict[str, int]:
        return self.add_item(user_id, product_id, quantity)

    def remove_from_cart(self, user_id: str, product_id: str) -> dict[str, int]:
        return self.remove_item(user_id, product_id)

    # ====================== CART DETAILS ======================

    def get_cart(self, user_id: str) -> dict[str, Any]:
        """
        Return the cart enriched with product details and a summary.

        Shape:
        {
            "items": [{"product_id", "name", "price", "quantity", "subtotal"}, ...],
            "summary": {"item_count": int, "total_items": int, "total_price": float},
            "ttl_seconds": int,
        }
        """
        raw_cart = self.redis.get_cart(user_id)
        items: list[dict[str, Any]] = []
        total_price = 0.0
        total_items = 0

        if raw_cart:
            product_ids = list(raw_cart.keys())
            placeholders = ",".join(["%s"] * len(product_ids))
            query = f"SELECT id, name, price FROM products WHERE id IN ({placeholders})"

            with self.db.get_cursor() as cursor:
                cursor.execute(query, product_ids)
                product_map = {row["id"]: row for row in cursor.fetchall()}

            for product_id, quantity in raw_cart.items():
                product = product_map.get(product_id)
                price = float(product["price"]) if product else 0.0
                subtotal = round(price * quantity, 2)
                items.append(
                    {
                        "product_id": product_id,
                        "name": product["name"] if product else "Unknown product",
                        "price": price,
                        "quantity": quantity,
                        "subtotal": subtotal,
                    }
                )
                total_price += subtotal
                total_items += quantity

        return {
            "items": items,
            "summary": {
                "item_count": len(items),
                "total_items": total_items,
                "total_price": round(total_price, 2),
            },
            "ttl_seconds": self.redis.cart_ttl(user_id),
        }

    def get_cart_total(self, user_id: str) -> float:
        """Calculate the total price of all items in the user's cart."""
        try:
            return self.get_cart(user_id)["summary"]["total_price"]
        except Exception as e:
            print(f"[CartService] Error calculating cart total: {e}")
            return 0.0

    # ====================== CHECKOUT ======================

    def convert_cart_to_order(self, user_id: str) -> dict[str, Any]:
        """
        Convert the user's current Redis cart into a PostgreSQL order.

        Runs as a single transaction: validates stock, inserts the order
        and its line items, and decrements product stock. The cart is only
        cleared after the transaction commits successfully.
        """
        raw_cart = self.redis.get_cart(user_id)
        if not raw_cart:
            raise CartError("Cart is empty")

        product_ids = list(raw_cart.keys())
        order_id = f"ORD-{uuid.uuid4().hex[:10].upper()}"

        with self.db.transaction() as cursor:
            placeholders = ",".join(["%s"] * len(product_ids))
            cursor.execute(
                f"SELECT id, name, price, stock FROM products WHERE id IN ({placeholders}) FOR UPDATE",
                product_ids,
            )
            products = {row["id"]: row for row in cursor.fetchall()}

            line_items = []
            total_amount = 0.0
            for product_id, quantity in raw_cart.items():
                product = products.get(product_id)
                if not product:
                    raise CartError(f"Product {product_id} no longer exists")
                if product["stock"] < quantity:
                    raise CartError(
                        f"Insufficient stock for {product['name']} "
                        f"(requested {quantity}, available {product['stock']})"
                    )
                unit_price = float(product["price"])
                line_items.append((product_id, quantity, unit_price))
                total_amount += unit_price * quantity

            cursor.execute(
                """
                INSERT INTO orders (id, user_id, order_date, total_amount, status)
                VALUES (%s, %s, %s, %s, 'completed')
                """,
                (order_id, user_id, datetime.now(), round(total_amount, 2)),
            )

            for product_id, quantity, unit_price in line_items:
                cursor.execute(
                    """
                    INSERT INTO order_items (order_id, product_id, quantity, unit_price)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (order_id, product_id, quantity, unit_price),
                )
                cursor.execute(
                    "UPDATE products SET stock = stock - %s WHERE id = %s",
                    (quantity, product_id),
                )

        # Only clear the cart once the transaction has committed successfully.
        self.clear_cart(user_id)

        return {
            "order_id": order_id,
            "user_id": user_id,
            "total_amount": round(total_amount, 2),
            "items": [
                {"product_id": pid, "quantity": qty, "unit_price": price}
                for pid, qty, price in line_items
            ],
        }


# Singleton
cart_service = CartService()
