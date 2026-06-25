"""Load data into Neo4j graph database.

Creates:
- User, Product, Category nodes
- BELONGS_TO, PURCHASED relationships
- VIEWED relationships (simulated)
"""


import pandas as pd

from src.db.neo4j_client import neo4j_client
from src.utils.data_parser import DataParser
from src.utils.purchase_generator import PurchaseGenerator


class GraphLoader:
    def __init__(self):
        self.neo4j = neo4j_client
        self.parser = DataParser()
        self.users = self.parser.parse_users()
        self.products = self.parser.parse_products()
        self.categories = self.parser.parse_categories()

    def create_constraints(self):
        """Create uniqueness constraints."""
        with self.neo4j.driver.session() as session:
            session.run("CREATE CONSTRAINT user_id IF NOT EXISTS FOR (u:User) REQUIRE u.id IS UNIQUE")
            session.run("CREATE CONSTRAINT product_id IF NOT EXISTS FOR (p:Product) REQUIRE p.id IS UNIQUE")
            session.run("CREATE CONSTRAINT category_id IF NOT EXISTS FOR (c:Category) REQUIRE c.id IS UNIQUE")
        print("Neo4j constraints created")

    def load_categories(self):
        with self.neo4j.driver.session() as session:
            for _, cat in self.categories.iterrows():
                session.run(
                    """
                    MERGE (c:Category {id: $id})
                    SET c.name = $name, c.description = $description
                    """,
                    {"id": cat["ID"], "name": cat["NAME"], "description": cat["DESCRIPTION"]}
                )
        print(f"Loaded {len(self.categories)} categories into Neo4j")

    def load_products(self):
        with self.neo4j.driver.session() as session:
            for _, prod in self.products.iterrows():
                session.run(
                    """
                    MERGE (p:Product {id: $id})
                    SET p.name = $name, p.price = $price, p.category = $category
                    """,
                    {
                        "id": prod["ID"],
                        "name": prod["NAME"],
                        "price": float(prod["PRICE"]),
                        "category": prod.get("CATEGORY", "")
                    }
                )
                # Create BELONGS_TO relationship
                session.run(
                    """
                    MATCH (p:Product {id: $pid})
                    MATCH (c:Category {name: $cat_name})
                    MERGE (p)-[:BELONGS_TO]->(c)
                    """,
                    {"pid": prod["ID"], "cat_name": prod.get("CATEGORY", "")}
                )
        print(f"Loaded {len(self.products)} products into Neo4j")

    def load_users(self):
        with self.neo4j.driver.session() as session:
            for _, user in self.users.iterrows():
                interests = user["INTERESTS"] if isinstance(user["INTERESTS"], list) else str(user.get("INTERESTS", "")).split(",")
                session.run(
                    """
                    MERGE (u:User {id: $id})
                    SET u.name = $name, u.join_date = $join_date, u.interests = $interests
                    """,
                    {
                        "id": user["ID"],
                        "name": user["NAME"],
                        "join_date": str(user["JOIN_DATE"]),
                        "interests": interests
                    }
                )
        print(f"Loaded {len(self.users)} users into Neo4j")

    def load_purchases(self, purchases: pd.DataFrame = None):
        """
        Load PURCHASED relationships into Neo4j.

        Accepts a pre-generated purchases DataFrame so the same purchase
        history can be loaded into both PostgreSQL and Neo4j. If none is
        given, a fresh one is generated (kept for backward compatibility
        with standalone `load_all()` runs).
        """
        if purchases is None:
            generator = PurchaseGenerator()
            purchases = generator.generate_purchases(100)

        with self.neo4j.driver.session() as session:
            count = 0
            for _, order in purchases.iterrows():
                for item in order["items"]:
                    session.run(
                        """
                        MATCH (u:User {id: $user_id})
                        MATCH (p:Product {id: $product_id})
                        MERGE (u)-[r:PURCHASED]->(p)
                        ON CREATE SET r.quantity = $qty, r.date = $date, r.order_id = $order_id
                        ON MATCH SET r.quantity = r.quantity + $qty
                        """,
                        {
                            "user_id": order["user_id"],
                            "product_id": item["product_id"],
                            "qty": item["quantity"],
                            "date": str(order["order_date"]),
                            "order_id": order["order_id"]
                        }
                    )
                    count += 1
        print(f"Created {count} purchased relationships in Neo4j")

    def load_all(self):
        self.create_constraints()
        self.load_categories()
        self.load_products()
        self.load_users()
        self.load_purchases()
        print("Neo4j graph data loading completed")


if __name__ == "__main__":
    loader = GraphLoader()
    loader.load_all()
