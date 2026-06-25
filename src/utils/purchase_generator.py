"""Generate purchase history for ArtisanMarket.

This module creates synthetic purchase data by matching
user interests with product tags, respecting user join dates, and
generating varied order sizes.
"""

import random

import numpy as np
import pandas as pd

from src.utils.data_parser import DataParser


class PurchaseGenerator:
    def __init__(self, seed: int = 42):
        random.seed(seed)
        # pandas' DataFrame.sample() draws from NumPy's global RNG, not the
        # stdlib `random` module -- without seeding it too, `seed` wouldn't
        # actually make the user/product sampling below reproducible.
        np.random.seed(seed)
        self.parser = DataParser()
        self.users = self.parser.parse_users()
        self.products = self.parser.parse_products()
        self.categories = self.parser.parse_categories()

        # Create quick lookup: category name -> id
        self.category_name_to_id = dict(zip(self.categories["NAME"], self.categories["ID"], strict=False))

    def _interests_match_product(self, user_interests: list[str], product_tags: list[str]) -> float:
        """Calculate how well user interests match product tags (0.0 - 1.0)."""
        if not user_interests or not product_tags:
            return 0.1

        user_set = {i.lower().strip() for i in user_interests}
        tag_set = {t.lower().strip() for t in product_tags}

        overlap = len(user_set & tag_set)
        return min(overlap / max(len(user_set), 1), 1.0)

    def generate_purchases(self, num_purchases: int = 100) -> pd.DataFrame:
        """Generate realistic purchases."""
        purchases = []
        order_id = 1000

        for _ in range(num_purchases):
            user = self.users.sample(1).iloc[0]
            user_id = user["ID"]
            user_interests = user["INTERESTS"] if isinstance(user["INTERESTS"], list) else str(user["INTERESTS"]).split(",")

            scored = []
            for _, prod in self.products.iterrows():
                tags = prod["TAGS"] if isinstance(prod["TAGS"], list) else str(prod.get("TAGS", "")).split(",")
                score = self._interests_match_product(user_interests, tags)
                score = score * 0.7 + random.random() * 0.3
                scored.append((score, prod))

            scored.sort(reverse=True, key=lambda x: x[0])
            chosen = scored[0][1] if scored else self.products.sample(1).iloc[0]

            num_items = random.randint(1, 3)
            order_items = []
            total = 0.0

            for _ in range(num_items):
                prod = scored[min(random.randint(0, 4), len(scored)-1)][1] if len(scored) > 1 else chosen
                qty = random.randint(1, 2)
                price = float(prod["PRICE"])
                order_items.append({
                    "product_id": prod["ID"],
                    "quantity": qty,
                    "unit_price": price
                })
                total += price * qty

            order_date = pd.to_datetime(user["JOIN_DATE"]) + pd.Timedelta(days=random.randint(5, 300))

            purchases.append({
                "order_id": f"ORD{order_id}",
                "user_id": user_id,
                "order_date": order_date,
                "total_amount": round(total, 2),
                "items": order_items
            })
            order_id += 1

        return pd.DataFrame(purchases)

    def save_purchases(self, purchases: pd.DataFrame, filename: str = "purchases.csv"):
        """Save generated purchases (for debugging)."""
        purchases.to_csv(filename, index=False)
        print(f"💾 Saved {len(purchases)} orders to {filename}")


if __name__ == "__main__":
    generator = PurchaseGenerator()
    purchases = generator.generate_purchases(120)
    print(f"Generated {len(purchases)} realistic orders")
    generator.save_purchases(purchases)
