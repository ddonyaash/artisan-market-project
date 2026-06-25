"""Content Service — read access to MongoDB's flexible document collections.

This is the missing piece that connects MongoDB to live traffic: before
this service existed, `document_loader.py` was the only code in the
project that ever touched MongoDB. The collections were populated but
never actually served to a client.
"""

from typing import Any

from src.db.mongodb_client import mongo_client


class ContentService:
    def __init__(self):
        self.mongo = mongo_client

    def get_reviews(self, product_id: str, limit: int = 10, skip: int = 0) -> dict[str, Any]:
        """Reviews for a product, most-helpful first, with nested comments intact."""
        collection = self.mongo.get_collection("reviews")
        cursor = (
            collection.find({"product_id": product_id}, {"_id": 0})
            .sort("helpful_votes", -1)
            .skip(skip)
            .limit(limit)
        )
        reviews = list(cursor)
        total = collection.count_documents({"product_id": product_id})

        return {
            "product_id": product_id,
            "total": total,
            "reviews": reviews,
        }

    def get_product_specs(self, product_id: str) -> dict[str, Any] | None:
        """Category-specific specification document for a single product."""
        collection = self.mongo.get_collection("product_specs")
        return collection.find_one({"product_id": product_id}, {"_id": 0})

    def get_seller_profile(self, seller_id: str) -> dict[str, Any] | None:
        """Rich seller profile: bio, portfolio, policies, social links."""
        collection = self.mongo.get_collection("seller_profiles")
        return collection.find_one({"seller_id": seller_id}, {"_id": 0})

    def get_user_preferences(self, user_id: str) -> dict[str, Any] | None:
        """Behavior/preference tracking document for a single user."""
        collection = self.mongo.get_collection("user_preferences")
        return collection.find_one({"user_id": user_id}, {"_id": 0})


# Singleton, mirroring the pattern used by the other services
content_service = ContentService()
