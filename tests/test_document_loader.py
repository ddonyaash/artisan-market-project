"""Tests for DocumentLoader."""

from unittest.mock import Mock, patch

import pandas as pd

from src.loaders.document_loader import DocumentLoader


class TestDocumentLoader:
    def setup_method(self):
        with patch("src.loaders.document_loader.mongo_client") as mock_mongo:
            self.mock_mongo = mock_mongo
            self.loader = DocumentLoader()
            self.loader.mongo = mock_mongo

            self.loader.products = pd.DataFrame([
                {"ID": "P001", "CATEGORY": "Home & Kitchen", "NAME": "Bowl", "SELLER_ID": "S001", "PRICE": 25.0}
            ])
            self.loader.users = pd.DataFrame([
                {"ID": "U001", "NAME": "User"}
            ])
            self.loader.sellers = pd.DataFrame([
                {"ID": "S001", "NAME": "Seller", "SPECIALTY": "Wood", "RATING": 4.5, "JOINED": "2023-01-01"}
            ])

    def test_load_product_specs(self):
        mock_collection = Mock()
        self.loader.mongo.get_collection.return_value = mock_collection

        self.loader.load_product_specs()
        mock_collection.insert_many.assert_called_once()

    def test_load_reviews(self):
        mock_collection = Mock()
        self.loader.mongo.get_collection.return_value = mock_collection

        self.loader.load_reviews(num_reviews=3)
        mock_collection.insert_many.assert_called_once()

    def test_generate_review_text(self):
        text = self.loader._generate_review_text(5, "Wooden Bowl")
        assert isinstance(text, str)
        assert len(text) > 5

    def test_generate_comments(self):
        comments = self.loader._generate_comments(5)
        assert isinstance(comments, list)

    def test_load_seller_profiles(self):
        mock_collection = Mock()
        self.loader.mongo.get_collection.return_value = mock_collection

        self.loader.load_seller_profiles()

        mock_collection.delete_many.assert_called_once_with({})
        mock_collection.insert_many.assert_called_once()
        inserted = mock_collection.insert_many.call_args[0][0]
        assert len(inserted) == 1
        profile = inserted[0]
        assert profile["seller_id"] == "S001"
        assert profile["specialty"] == "Wood"
        # The one product belonging to S001 should show up in the portfolio
        assert any(item["product_id"] == "P001" for item in profile["portfolio"])

    def test_load_user_preferences(self):
        mock_collection = Mock()
        self.loader.mongo.get_collection.return_value = mock_collection
        # load_user_preferences reads INTERESTS off each user row
        self.loader.users = pd.DataFrame([{"ID": "U001", "NAME": "User", "INTERESTS": ["wood", "ceramics"]}])

        self.loader.load_user_preferences()

        mock_collection.delete_many.assert_called_once_with({})
        mock_collection.insert_many.assert_called_once()
        inserted = mock_collection.insert_many.call_args[0][0]
        assert len(inserted) == 1
        assert inserted[0]["user_id"] == "U001"
        assert inserted[0]["interests"] == ["wood", "ceramics"]
        assert "favorite_categories" in inserted[0]

    def test_load_all(self):
        self.loader.load_product_specs = Mock()
        self.loader.load_reviews = Mock()
        self.loader.load_seller_profiles = Mock()
        self.loader.load_user_preferences = Mock()

        self.loader.load_all()

        self.loader.load_product_specs.assert_called_once()
        self.loader.load_reviews.assert_called_once()
        self.loader.load_seller_profiles.assert_called_once()
        self.loader.load_user_preferences.assert_called_once()
