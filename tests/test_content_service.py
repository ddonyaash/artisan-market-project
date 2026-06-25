"""Tests for ContentService — the read-access layer over MongoDB.

Uses mongomock so no live MongoDB server is required.
"""

import mongomock

from src.services.content_service import ContentService


class TestContentService:
    def setup_method(self):
        self.service = ContentService()
        client = mongomock.MongoClient()
        db = client["artisan_market"]
        self.service.mongo = type(
            "M", (), {"get_collection": staticmethod(lambda name, db=db: db[name])}
        )()
        self.db = db

    # ---------------- reviews ----------------

    def test_get_reviews_returns_sorted_by_helpful_votes(self):
        self.db["reviews"].insert_many([
            {"product_id": "P001", "user_id": "U001", "rating": 5, "helpful_votes": 2, "comments": []},
            {"product_id": "P001", "user_id": "U002", "rating": 4, "helpful_votes": 10, "comments": []},
            {"product_id": "P002", "user_id": "U003", "rating": 3, "helpful_votes": 50, "comments": []},
        ])

        result = self.service.get_reviews("P001")

        assert result["product_id"] == "P001"
        assert result["total"] == 2
        assert [r["helpful_votes"] for r in result["reviews"]] == [10, 2]
        # _id must not leak into the API response
        assert all("_id" not in r for r in result["reviews"])

    def test_get_reviews_preserves_nested_comments(self):
        self.db["reviews"].insert_one({
            "product_id": "P001",
            "rating": 5,
            "helpful_votes": 1,
            "comments": [{"user_name": "Alice", "content": "I agree!"}],
        })

        result = self.service.get_reviews("P001")

        assert result["reviews"][0]["comments"] == [{"user_name": "Alice", "content": "I agree!"}]

    def test_get_reviews_pagination(self):
        self.db["reviews"].insert_many(
            [{"product_id": "P001", "rating": 5, "helpful_votes": i} for i in range(5)]
        )

        page1 = self.service.get_reviews("P001", limit=2, skip=0)
        page2 = self.service.get_reviews("P001", limit=2, skip=2)

        assert page1["total"] == 5
        assert len(page1["reviews"]) == 2
        assert len(page2["reviews"]) == 2
        # No overlap between pages
        ids_p1 = {r["helpful_votes"] for r in page1["reviews"]}
        ids_p2 = {r["helpful_votes"] for r in page2["reviews"]}
        assert ids_p1.isdisjoint(ids_p2)

    def test_get_reviews_empty_for_unknown_product(self):
        result = self.service.get_reviews("P999")
        assert result["total"] == 0
        assert result["reviews"] == []

    # ---------------- product specs ----------------

    def test_get_product_specs_found(self):
        self.db["product_specs"].insert_one({
            "product_id": "P001",
            "category": "Home & Kitchen",
            "specs": {"material": "Acacia Wood", "weight_kg": 1.2},
        })

        specs = self.service.get_product_specs("P001")

        assert specs["category"] == "Home & Kitchen"
        assert specs["specs"]["material"] == "Acacia Wood"
        assert "_id" not in specs

    def test_get_product_specs_not_found_returns_none(self):
        assert self.service.get_product_specs("P999") is None

    # ---------------- seller profile ----------------

    def test_get_seller_profile_found(self):
        self.db["seller_profiles"].insert_one({
            "seller_id": "S001",
            "name": "Acme Crafts",
            "portfolio": [{"product_id": "P001", "name": "Bowl"}],
        })

        profile = self.service.get_seller_profile("S001")

        assert profile["name"] == "Acme Crafts"
        assert profile["portfolio"][0]["product_id"] == "P001"

    def test_get_seller_profile_not_found_returns_none(self):
        assert self.service.get_seller_profile("S999") is None

    # ---------------- user preferences ----------------

    def test_get_user_preferences_found(self):
        self.db["user_preferences"].insert_one({
            "user_id": "U001",
            "favorite_categories": ["Home & Kitchen", "Jewelry"],
            "price_sensitivity": "moderate",
        })

        prefs = self.service.get_user_preferences("U001")

        assert prefs["price_sensitivity"] == "moderate"
        assert "Jewelry" in prefs["favorite_categories"]

    def test_get_user_preferences_not_found_returns_none(self):
        assert self.service.get_user_preferences("U999") is None
