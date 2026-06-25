"""MongoDB connection and utilities."""

from pymongo import MongoClient
from pymongo.database import Database

from src.config import MONGO_CONFIG


class MongoDBClient:
    def __init__(self):
        self.client = MongoClient(MONGO_CONFIG["uri"])
        self.db: Database = self.client[MONGO_CONFIG["database"]]

    def get_collection(self, name: str):
        """Get a MongoDB collection."""
        return self.db[name]

    def create_indexes(self):
        """Create necessary indexes."""
        reviews = self.db["reviews"]
        specs = self.db["product_specs"]
        seller_profiles = self.db["seller_profiles"]
        user_preferences = self.db["user_preferences"]

        reviews.create_index("product_id")
        reviews.create_index([("product_id", 1), ("created_at", -1)])
        reviews.create_index("user_id")
        reviews.create_index("rating")

        specs.create_index("product_id", unique=True)

        seller_profiles.create_index("seller_id", unique=True)

        user_preferences.create_index("user_id", unique=True)



# Singleton instance
mongo_client = MongoDBClient()
