"""Tests for GraphLoader."""

from unittest.mock import MagicMock, Mock

import pandas as pd

from src.loaders.graph_loader import GraphLoader


class TestGraphLoader:
    def setup_method(self):
        self.loader = GraphLoader()
        self.loader.neo4j = MagicMock()

    def test_create_constraints(self):
        self.loader.create_constraints()
        assert self.loader.neo4j.driver.session.called

    def test_load_categories(self):
        mock_categories = MagicMock()
        mock_categories.__len__.return_value = 6
        mock_categories.iterrows.return_value = [(0, {"ID": "C001", "NAME": "Home", "DESCRIPTION": "desc"})]

        self.loader.categories = mock_categories

        self.loader.load_categories()
        assert self.loader.neo4j.driver.session.called

    def test_load_products(self):
        self.loader.products = pd.DataFrame(
            [{"ID": "P001", "NAME": "Bowl", "PRICE": 10.0, "CATEGORY": "Home & Kitchen"}]
        )

        mock_session = MagicMock()
        self.loader.neo4j.driver.session.return_value.__enter__.return_value = mock_session

        self.loader.load_products()
        # One MERGE for the product node + one MERGE for BELONGS_TO
        assert mock_session.run.call_count == 2

    def test_load_users(self):
        self.loader.users = pd.DataFrame(
            [{"ID": "U001", "NAME": "Alice", "JOIN_DATE": "2023-01-01", "INTERESTS": ["wood", "ceramics"]}]
        )

        mock_session = MagicMock()
        self.loader.neo4j.driver.session.return_value.__enter__.return_value = mock_session

        self.loader.load_users()
        mock_session.run.assert_called_once()
        call_args = mock_session.run.call_args[0][1]
        assert call_args["interests"] == ["wood", "ceramics"]

    def test_load_purchases_with_provided_dataframe(self):
        """load_purchases should use the given DataFrame instead of generating a new one."""
        purchases = pd.DataFrame([
            {
                "order_id": "ORD-0001",
                "user_id": "U001",
                "order_date": "2024-01-01",
                "total_amount": 20.0,
                "items": [
                    {"product_id": "P001", "quantity": 2, "unit_price": 10.0},
                ],
            }
        ])

        mock_session = MagicMock()
        self.loader.neo4j.driver.session.return_value.__enter__.return_value = mock_session

        self.loader.load_purchases(purchases)

        mock_session.run.assert_called_once()
        params = mock_session.run.call_args[0][1]
        assert params["user_id"] == "U001"
        assert params["product_id"] == "P001"
        assert params["qty"] == 2

    def test_load_purchases_generates_when_not_provided(self):
        """Backward compatibility: load_purchases() with no args still works."""
        mock_session = MagicMock()
        self.loader.neo4j.driver.session.return_value.__enter__.return_value = mock_session

        fake_generator = Mock()
        fake_generator.generate_purchases.return_value = pd.DataFrame([
            {
                "order_id": "ORD-0002",
                "user_id": "U002",
                "order_date": "2024-01-02",
                "total_amount": 10.0,
                "items": [{"product_id": "P002", "quantity": 1, "unit_price": 10.0}],
            }
        ])

        import src.loaders.graph_loader as graph_loader_module
        original_generator_cls = graph_loader_module.PurchaseGenerator
        graph_loader_module.PurchaseGenerator = Mock(return_value=fake_generator)
        try:
            self.loader.load_purchases()
        finally:
            graph_loader_module.PurchaseGenerator = original_generator_cls

        fake_generator.generate_purchases.assert_called_once_with(100)
        mock_session.run.assert_called_once()

    def test_load_all(self):
        self.loader.create_constraints = Mock()
        self.loader.load_categories = Mock()
        self.loader.load_products = Mock()
        self.loader.load_users = Mock()
        self.loader.load_purchases = Mock()

        self.loader.load_all()

        self.loader.create_constraints.assert_called_once()
        self.loader.load_categories.assert_called_once()
        self.loader.load_products.assert_called_once()
        self.loader.load_users.assert_called_once()
        self.loader.load_purchases.assert_called_once()
