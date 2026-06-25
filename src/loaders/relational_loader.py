"""Load data into PostgreSQL database."""

import pandas as pd

from src.db.postgres_client import db
from src.utils.data_parser import DataParser


class RelationalLoader:
    def __init__(self):
        self.db = db
        self.parser = DataParser()

    def load_categories(self):
        """Load categories into PostgreSQL."""
        categories = self.parser.parse_categories()

        with self.db.get_cursor() as cursor:
            for _, row in categories.iterrows():
                query = """
                    INSERT INTO categories (id, name, description)
                    VALUES (%(ID)s, %(NAME)s, %(DESCRIPTION)s)
                    ON CONFLICT (id) DO NOTHING;
                """
                cursor.execute(query, row.to_dict())

        print(f"Loaded {len(categories)} categories")

    def load_sellers(self):
        """Load sellers into PostgreSQL."""
        sellers = self.parser.parse_sellers()
        with self.db.get_cursor() as cursor:
            for _, row in sellers.iterrows():
                query = """
                    INSERT INTO sellers (id, name, specialty, rating, joined)
                    VALUES (%(id)s, %(name)s, %(specialty)s, %(rating)s, %(joined)s)
                    ON CONFLICT (id) DO NOTHING;
                """
                cursor.execute(query, {
                    "id": row["ID"],
                    "name": row["NAME"],
                    "specialty": row["SPECIALTY"],
                    "rating": row["RATING"],
                    "joined": row["JOINED"]
                })
        print(f"Loaded {len(sellers)} sellers")

    def load_users(self):
        """Load users into PostgreSQL."""
        users = self.parser.parse_users()
        with self.db.get_cursor() as cursor:
            for _, row in users.iterrows():
                interests_str = ",".join(row["INTERESTS"]) if isinstance(row["INTERESTS"], list) else str(row["INTERESTS"])
                query = """
                    INSERT INTO users (id, name, email, join_date, location, interests)
                    VALUES (%(id)s, %(name)s, %(email)s, %(join_date)s, %(location)s, %(interests)s)
                    ON CONFLICT (id) DO NOTHING;
                """
                cursor.execute(query, {
                    "id": row["ID"],
                    "name": row["NAME"],
                    "email": row["EMAIL"],
                    "join_date": row["JOIN_DATE"],
                    "location": row["LOCATION"],
                    "interests": interests_str
                })
        print(f"Loaded {len(users)} users")

    def load_products(self):
        """Load products into PostgreSQL with proper foreign keys."""
        products = self.parser.parse_products()
        categories = self.parser.parse_categories()

        category_map = dict(zip(categories["NAME"], categories["ID"], strict=False))

        with self.db.get_cursor() as cursor:
            for _, row in products.iterrows():
                tags_str = ",".join(row["TAGS"]) if isinstance(row["TAGS"], list) else str(row.get("TAGS", ""))
                category_name = row.get("CATEGORY", "")
                category_id = category_map.get(category_name, "C001")

                query = """
                    INSERT INTO products (id, name, category_id, price, seller_id, description, tags, stock)
                    VALUES (%(ID)s, %(NAME)s, %(category_id)s, %(PRICE)s, %(SELLER_ID)s,
                            %(DESCRIPTION)s, %(tags)s, %(STOCK)s)
                    ON CONFLICT (id) DO NOTHING;
                """
                cursor.execute(query, {
                    "ID": row["ID"],
                    "NAME": row["NAME"],
                    "category_id": category_id,
                    "PRICE": float(row["PRICE"]),
                    "SELLER_ID": row["SELLER_ID"],
                    "DESCRIPTION": row["DESCRIPTION"],
                    "tags": tags_str,
                    "STOCK": int(row["STOCK"])
                })
        print(f"Loaded {len(products)} products")

    def load_purchases(self, purchases: pd.DataFrame):
        """
        Load generated purchase orders and their line items into PostgreSQL.

        Idempotent: orders that already exist (by id) are skipped entirely,
        including their order_items, so re-running this with the same
        DataFrame won't create duplicate line items.
        """
        loaded_orders = 0
        loaded_items = 0

        with self.db.get_cursor() as cursor:
            for _, order in purchases.iterrows():
                order_id = order["order_id"]

                cursor.execute("SELECT 1 FROM orders WHERE id = %s", (order_id,))
                if cursor.fetchone():
                    continue

                cursor.execute(
                    """
                    INSERT INTO orders (id, user_id, order_date, total_amount, status)
                    VALUES (%(order_id)s, %(user_id)s, %(order_date)s, %(total_amount)s, 'completed');
                    """,
                    {
                        "order_id": order_id,
                        "user_id": order["user_id"],
                        "order_date": order["order_date"],
                        "total_amount": float(order["total_amount"]),
                    },
                )
                loaded_orders += 1

                for item in order["items"]:
                    cursor.execute(
                        """
                        INSERT INTO order_items (order_id, product_id, quantity, unit_price)
                        VALUES (%(order_id)s, %(product_id)s, %(quantity)s, %(unit_price)s);
                        """,
                        {
                            "order_id": order_id,
                            "product_id": item["product_id"],
                            "quantity": item["quantity"],
                            "unit_price": float(item["unit_price"]),
                        },
                    )
                    loaded_items += 1

        print(f"Loaded {loaded_orders} orders ({loaded_items} order items) into PostgreSQL")

    def load_all(self):
        """Load all relational data in correct order."""
        print("Creating database schema...")
        self.db.create_tables()

        print("Loading categories...")
        self.load_categories()

        print("Loading sellers...")
        self.load_sellers()

        print("Loading users...")
        self.load_users()

        print("Loading products...")
        self.load_products()

        print("Relational data loading completed successfully")


if __name__ == "__main__":
    loader = RelationalLoader()
    loader.load_all()
