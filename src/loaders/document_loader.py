"""Load data into MongoDB (document store).

Stores flexible data:
- Product reviews with nested comments
- Product specifications (varies by category)
- Seller profiles with portfolio items
- User preferences / behavior tracking
"""

import random
from datetime import UTC, datetime, timedelta
from typing import Any

from faker import Faker

from src.db.mongodb_client import mongo_client
from src.utils.data_parser import DataParser


class DocumentLoader:
    def __init__(self):
        self.mongo = mongo_client
        self.parser = DataParser()
        self.products = self.parser.parse_products()
        self.users = self.parser.parse_users()
        self.sellers = self.parser.parse_sellers()
        self.fake = Faker()

    # ====================== PRODUCT SPECS ======================

    def load_product_specs(self):
        """Load variable product specifications into MongoDB."""
        specs_collection = self.mongo.get_collection("product_specs")
        specs_collection.delete_many({})

        specs_data = []
        for _, prod in self.products.iterrows():
            category = prod.get("CATEGORY", "")
            spec = {
                "product_id": prod["ID"],
                "category": category,
                "specs": self._generate_specs_for_category(category, prod),
                "last_updated": datetime.now(UTC)
            }
            specs_data.append(spec)

        if specs_data:
            specs_collection.insert_many(specs_data)
        print(f"Loaded {len(specs_data)} product specifications into MongoDB")

    def _generate_specs_for_category(self, category: str, product: dict) -> dict[str, Any]:
        """Generate rich, category-specific specifications."""
        base = {
            "material": random.choice([
                "Acacia Wood", "Ceramic", "Sterling Silver", "Recycled Cotton",
                "Blown Glass", "Full-grain Leather"
            ]),
            "handmade": True,
            "weight_kg": round(random.uniform(0.15, 4.2), 2),
            "origin": random.choice(["USA", "Portugal", "India", "Vietnam", "Mexico", "Italy"]),
            "sustainability": random.choice([
                "Eco-friendly", "Recycled materials", "Responsibly sourced", "Carbon neutral"
            ])
        }

        if any(x in category for x in ["Kitchen", "Home"]):
            base.update({
                "care_instructions": random.choice([
                    ["Hand wash only", "Dry immediately"],
                    ["Wipe with damp cloth", "Avoid direct sunlight"],
                    ["Season with mineral oil monthly"]
                ]),
                "dimensions_cm": {
                    "length": random.randint(8, 45),
                    "width": random.randint(8, 35),
                    "height": random.randint(4, 28)
                }
            })
        elif "Jewelry" in category:
            base.update({
                "metal": random.choice(["Sterling Silver 925", "14k Gold Filled", "Copper", "Brass"]),
                "stone_type": random.choice(["None", "Turquoise", "Amethyst", "Rose Quartz", "Labradorite"]),
                "adjustable": random.random() > 0.4,
                "hypoallergenic": random.random() > 0.3
            })
        elif "Fashion" in category:
            base.update({
                "size": random.choice(["XS", "S", "M", "L", "XL", "One Size"]),
                "color": random.choice(["Natural", "Olive", "Terracotta", "Indigo", "Cream", "Charcoal"]),
                "season": random.choice(["All Season", "Fall/Winter", "Spring/Summer"]),
                "care": "Machine wash cold, line dry" if "Wool" not in product.get("NAME", "") else "Dry clean only"
            })

        return {k: v for k, v in base.items() if v is not None}

    # ====================== REVIEWS ======================

    def load_reviews(self, num_reviews: int = 120):
        """Generate product reviews with nested comments."""
        reviews_collection = self.mongo.get_collection("reviews")
        reviews_collection.delete_many({})

        reviews = []
        titles = {
            5: ["Absolutely love it!", "Exceeded expectations", "Perfect in every way",
                "My new favorite", "Stunning quality"],
            4: ["Really nice", "Very happy with it", "Good quality",
                "Would recommend", "Solid purchase"],
            3: ["It's okay", "Decent quality", "As expected", "Fine for the price"],
            2: ["Disappointed", "Not what I hoped for", "Quality issues"]
        }

        for _ in range(num_reviews):
            product = self.products.sample(1).iloc[0]
            user = self.users.sample(1).iloc[0]

            rating = random.choices([2, 3, 4, 5], weights=[5, 15, 35, 45])[0]

            review = {
                "product_id": product["ID"],
                "user_id": user["ID"],
                "user_name": user["NAME"],
                "rating": rating,
                "title": random.choice(titles.get(rating, titles[4])),
                "content": self._generate_review_text(rating, product["NAME"]),
                "helpful_votes": random.randint(0, 42),
                "verified_purchase": random.random() > 0.15,
                "created_at": datetime.now(UTC) - timedelta(days=random.randint(2, 420)),
                "images": [self.fake.image_url() for _ in range(random.randint(0, 2))],
                "comments": self._generate_comments(rating)
            }
            reviews.append(review)

        if reviews:
            reviews_collection.insert_many(reviews)
        print(f"Loaded {len(reviews)} diverse reviews into MongoDB")

    def _generate_review_text(self, rating: int, product_name: str) -> str:
        """Generate review text using Faker for more natural language."""
        if rating >= 5:
            opener = random.choice([f"Absolutely love my {product_name}! ", f"This {product_name} exceeded my expectations. ", ""])
            return opener + self.fake.paragraph(nb_sentences=random.randint(2, 3))
        elif rating == 4:
            opener = random.choice([f"Happy with the {product_name}. ", ""])
            return opener + self.fake.paragraph(nb_sentences=2)
        else:
            return f"The {product_name} was okay. " + self.fake.sentence() + " Could be better."

    def _generate_comments(self, rating: int) -> list[dict]:
        """Generate nested comments under a review"""
        comments = []
        if rating >= 4 and random.random() > 0.45:
            num_comments = random.randint(1, 2)
            for _ in range(num_comments):
                comments.append({
                    "user_name": self.fake.name(),
                    "content": self.fake.sentence(nb_words=random.randint(5, 12)),
                    "created_at": datetime.now(UTC) - timedelta(days=random.randint(1, 30))
                })
        return comments

    # ====================== SELLER PROFILES ======================

    def load_seller_profiles(self):
        """Load rich seller profiles with portfolio items into MongoDB."""
        profiles_collection = self.mongo.get_collection("seller_profiles")
        profiles_collection.delete_many({})

        profiles = []
        for _, seller in self.sellers.iterrows():
            seller_products = self.products[self.products["SELLER_ID"] == seller["ID"]]
            portfolio = [
                {
                    "product_id": prod["ID"],
                    "name": prod["NAME"],
                    "image_url": self.fake.image_url(),
                    "featured": random.random() > 0.7,
                }
                for _, prod in seller_products.head(5).iterrows()
            ]

            profile = {
                "seller_id": seller["ID"],
                "name": seller["NAME"],
                "specialty": seller["SPECIALTY"],
                "rating": float(seller["RATING"]),
                "joined": seller["JOINED"].isoformat() if hasattr(seller["JOINED"], "isoformat") else str(seller["JOINED"]),
                "bio": self.fake.paragraph(nb_sentences=3),
                "location": self.fake.city(),
                "social_links": {
                    "instagram": f"https://instagram.com/{self.fake.user_name()}",
                    "website": self.fake.url(),
                },
                "portfolio": portfolio,
                "total_products": len(seller_products),
                "response_time_hours": random.choice([1, 2, 4, 12, 24]),
                "policies": {
                    "returns": random.choice(["30-day returns", "14-day returns", "No returns on custom orders"]),
                    "shipping": random.choice(["Ships in 1-3 days", "Ships in 3-5 days", "Made to order, 1-2 weeks"]),
                },
            }
            profiles.append(profile)

        if profiles:
            profiles_collection.insert_many(profiles)
        print(f"Loaded {len(profiles)} seller profiles into MongoDB")

    # ====================== USER PREFERENCES ======================

    def load_user_preferences(self):
        """Load user behavior/preference tracking documents into MongoDB."""
        prefs_collection = self.mongo.get_collection("user_preferences")
        prefs_collection.delete_many({})

        all_categories = sorted(self.products["CATEGORY"].dropna().unique().tolist())

        preferences = []
        for _, user in self.users.iterrows():
            interests = user["INTERESTS"] if isinstance(user["INTERESTS"], list) else str(user["INTERESTS"]).split(",")
            favorite_categories = random.sample(all_categories, k=min(2, len(all_categories)))
            viewed_products = self.products.sample(min(5, len(self.products)))["ID"].tolist()

            pref = {
                "user_id": user["ID"],
                "interests": [i.strip() for i in interests if i.strip()],
                "favorite_categories": favorite_categories,
                "price_sensitivity": random.choice(["budget", "moderate", "premium"]),
                "preferred_communication": random.choice(["email", "sms", "app_notification"]),
                "recently_viewed": viewed_products,
                "search_history": random.sample(
                    ["handmade gifts", "wooden decor", "ceramic mugs", "sustainable fashion", "jewelry"],
                    k=random.randint(0, 3),
                ),
                "newsletter_subscribed": random.random() > 0.3,
                "last_active": (datetime.now(UTC) - timedelta(days=random.randint(0, 60))),
            }
            preferences.append(pref)

        if preferences:
            prefs_collection.insert_many(preferences)
        print(f"Loaded {len(preferences)} user preference profiles into MongoDB")

    # ====================== MAIN ======================

    def load_all(self):
        self.load_product_specs()
        self.load_reviews(num_reviews=120)
        self.load_seller_profiles()
        self.load_user_preferences()
        print("MongoDB document data loading completed")


if __name__ == "__main__":
    loader = DocumentLoader()
    loader.load_all()
