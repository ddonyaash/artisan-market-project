"""Phase 2: Purchase generation and loading.

Generates a single, consistent batch of purchase history and loads it
into BOTH PostgreSQL (orders/order_items) and Neo4j (PURCHASED
relationships), as required by the assignment. Generating purchases
once and reusing the same DataFrame for both databases keeps the two
data stores consistent with each other.
"""

import pandas as pd

from src.loaders.graph_loader import GraphLoader
from src.loaders.relational_loader import RelationalLoader
from src.utils.purchase_generator import PurchaseGenerator


def generate_and_load_purchases(num_purchases: int = 100) -> pd.DataFrame:
    """Generate purchases and load the exact same data into Postgres and Neo4j."""
    print(f"Generating {num_purchases} purchases...")
    generator = PurchaseGenerator()
    purchases = generator.generate_purchases(num_purchases)

    print("Loading purchases into PostgreSQL (orders/order_items)...")
    RelationalLoader().load_purchases(purchases)

    print("Loading purchases into Neo4j (PURCHASED relationships)...")
    GraphLoader().load_purchases(purchases)

    print(f"Purchase generation and loading complete: {len(purchases)} orders in both databases")
    return purchases


if __name__ == "__main__":
    generate_and_load_purchases(100)
