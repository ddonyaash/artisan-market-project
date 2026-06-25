"""Tests for RelationalLoader."""

from unittest.mock import MagicMock, Mock, patch

import pandas as pd

from src.loaders.relational_loader import RelationalLoader


class TestRelationalLoader:
    def setup_method(self):
        self.loader = RelationalLoader()
        # Without this, `self.loader.parser` is a real DataParser and the
        # `.return_value = ...` assignments below would silently do nothing,
        # making these tests run against the real CSVs instead of the
        # controlled fixtures defined here.
        self.loader.parser = Mock()

    @patch("src.db.postgres_client.db.get_cursor")
    def test_load_categories(self, mock_get_cursor):
        # Using a real (tiny) DataFrame -- not a Mock -- so iterrows() yields
        # genuine pandas Series and `row.to_dict()` in the loader works
        # exactly as it would against the real CSV.
        self.loader.parser.parse_categories.return_value = pd.DataFrame(
            [{"ID": "C001", "NAME": "Home", "DESCRIPTION": "desc"}]
        )

        mock_cursor = MagicMock()
        mock_get_cursor.return_value.__enter__.return_value = mock_cursor

        self.loader.load_categories()
        assert mock_cursor.execute.called

    @patch("src.db.postgres_client.db.get_cursor")
    def test_load_sellers(self, mock_get_cursor):
        self.loader.parser.parse_sellers.return_value = pd.DataFrame(
            [{"ID": "S001", "NAME": "Seller", "SPECIALTY": "Wood", "RATING": 4.5, "JOINED": "2023-01-01"}]
        )

        mock_cursor = MagicMock()
        mock_get_cursor.return_value.__enter__.return_value = mock_cursor

        self.loader.load_sellers()
        assert mock_cursor.execute.called

    @patch("src.db.postgres_client.db.get_cursor")
    def test_load_users(self, mock_get_cursor):
        self.loader.parser.parse_users.return_value = pd.DataFrame(
            [{"ID": "U001", "NAME": "User", "EMAIL": "test@test.com",
              "JOIN_DATE": "2023-01-01", "LOCATION": "City", "INTERESTS": ["craft"]}]
        )

        mock_cursor = MagicMock()
        mock_get_cursor.return_value.__enter__.return_value = mock_cursor

        self.loader.load_users()
        assert mock_cursor.execute.called

    @patch("src.db.postgres_client.db.get_cursor")
    def test_load_products(self, mock_get_cursor):
        self.loader.parser.parse_products.return_value = pd.DataFrame(
            [{"ID": "P001", "NAME": "Product", "CATEGORY": "Home",
              "PRICE": 10.0, "SELLER_ID": "S001", "DESCRIPTION": "desc",
              "TAGS": ["tag"], "STOCK": 5}]
        )
        self.loader.parser.parse_categories.return_value = pd.DataFrame(
            [{"NAME": "Home", "ID": "C001"}]
        )

        mock_cursor = MagicMock()
        mock_get_cursor.return_value.__enter__.return_value = mock_cursor

        self.loader.load_products()
        assert mock_cursor.execute.called

    def test_load_products_falls_back_to_default_category(self):
        """Products whose CATEGORY isn't in the categories table still load,
        using the documented fallback category id instead of crashing."""
        self.loader.parser.parse_products.return_value = pd.DataFrame(
            [{"ID": "P001", "NAME": "Mystery Item", "CATEGORY": "Nonexistent Category",
              "PRICE": 10.0, "SELLER_ID": "S001", "DESCRIPTION": "desc",
              "TAGS": ["tag"], "STOCK": 5}]
        )
        self.loader.parser.parse_categories.return_value = pd.DataFrame(
            [{"NAME": "Home", "ID": "C001"}]
        )

        with patch("src.db.postgres_client.db.get_cursor") as mock_get_cursor:
            mock_cursor = MagicMock()
            mock_get_cursor.return_value.__enter__.return_value = mock_cursor
            self.loader.load_products()
            assert mock_cursor.execute.called

    def test_load_all(self):
        # `self.loader.db` was already bound to the real singleton in
        # setup_method, before any patch could take effect, so we replace
        # it directly here instead of patching the module-level name
        # (which would only affect lookups made *after* the patch starts).
        mock_db = Mock()
        self.loader.db = mock_db
        self.loader.load_categories = Mock()
        self.loader.load_sellers = Mock()
        self.loader.load_users = Mock()
        self.loader.load_products = Mock()

        self.loader.load_all()

        mock_db.create_tables.assert_called_once()
        self.loader.load_categories.assert_called_once()
        self.loader.load_sellers.assert_called_once()
        self.loader.load_users.assert_called_once()
        self.loader.load_products.assert_called_once()

    @patch("src.db.postgres_client.db.get_cursor")
    def test_load_purchases_inserts_orders_and_items(self, mock_get_cursor):
        purchases = pd.DataFrame([
            {
                "order_id": "ORD-0001",
                "user_id": "U001",
                "order_date": "2024-01-01",
                "total_amount": 25.0,
                "items": [
                    {"product_id": "P001", "quantity": 2, "unit_price": 10.0},
                    {"product_id": "P002", "quantity": 1, "unit_price": 5.0},
                ],
            }
        ])

        mock_cursor = MagicMock()
        # SELECT 1 FROM orders WHERE id = ... -> no existing order
        mock_cursor.fetchone.return_value = None
        mock_get_cursor.return_value.__enter__.return_value = mock_cursor

        self.loader.load_purchases(purchases)

        # 1 SELECT + 1 order INSERT + 2 item INSERTs = 4 execute calls
        assert mock_cursor.execute.call_count == 4

    @patch("src.db.postgres_client.db.get_cursor")
    def test_load_purchases_skips_existing_orders(self, mock_get_cursor):
        """Re-loading the same purchases should not duplicate order_items."""
        purchases = pd.DataFrame([
            {
                "order_id": "ORD-0001",
                "user_id": "U001",
                "order_date": "2024-01-01",
                "total_amount": 25.0,
                "items": [{"product_id": "P001", "quantity": 2, "unit_price": 10.0}],
            }
        ])

        mock_cursor = MagicMock()
        # Order already exists -> only the SELECT should run, no inserts
        mock_cursor.fetchone.return_value = (1,)
        mock_get_cursor.return_value.__enter__.return_value = mock_cursor

        self.loader.load_purchases(purchases)

        assert mock_cursor.execute.call_count == 1
