"""Tests for PurchaseGenerator and the purchase_loader orchestration module."""

from unittest.mock import MagicMock, patch

import pandas as pd

from src.loaders.purchase_loader import generate_and_load_purchases
from src.utils.purchase_generator import PurchaseGenerator


class TestPurchaseGenerator:
    def setup_method(self):
        self.generator = PurchaseGenerator()

    def test_generate_purchases(self):
        purchases = self.generator.generate_purchases(num_purchases=20)
        assert not purchases.empty
        assert len(purchases) == 20
        assert {"order_id", "user_id", "order_date", "total_amount", "items"}.issubset(purchases.columns)

    def test_generate_purchases_respects_user_join_date(self):
        purchases = self.generator.generate_purchases(num_purchases=10)
        assert not purchases.empty
        assert len(purchases) == 10
        for _, order in purchases.iterrows():
            user_join_date = self.generator.users.loc[
                self.generator.users["ID"] == order["user_id"], "JOIN_DATE"
            ].iloc[0]
            assert pd.to_datetime(order["order_date"]) >= pd.to_datetime(user_join_date)

    def test_generate_purchases_is_deterministic_for_a_given_seed(self):
        """Re-running with the same seed should produce the same purchase history --
        this is what lets PostgreSQL and Neo4j be loaded from independent calls
        and still agree (though `purchase_loader` now avoids relying on this by
        generating purchases exactly once and reusing the DataFrame for both)."""
        purchases_a = PurchaseGenerator(seed=42).generate_purchases(15)
        purchases_b = PurchaseGenerator(seed=42).generate_purchases(15)
        assert purchases_a["order_id"].tolist() == purchases_b["order_id"].tolist()
        assert purchases_a["user_id"].tolist() == purchases_b["user_id"].tolist()


class TestPurchaseLoaderOrchestration:
    """Tests for src.loaders.purchase_loader.generate_and_load_purchases, which
    generates purchases ONCE and feeds the identical DataFrame to both
    PostgreSQL and Neo4j loaders (replacing the old behaviour where each
    database independently regenerated its own random purchase history)."""

    @patch("src.loaders.purchase_loader.PurchaseGenerator")
    @patch("src.loaders.purchase_loader.GraphLoader")
    @patch("src.loaders.purchase_loader.RelationalLoader")
    def test_generate_and_load_all(self, mock_relational_cls, mock_graph_cls, mock_generator_cls):
        fake_purchases = pd.DataFrame([
            {
                "order_id": "ORD-0001",
                "user_id": "U001",
                "order_date": "2024-01-01",
                "total_amount": 10.0,
                "items": [{"product_id": "P001", "quantity": 1, "unit_price": 10.0}],
            }
        ])
        mock_generator_cls.return_value.generate_purchases.return_value = fake_purchases

        result = generate_and_load_purchases(num_purchases=1)

        # Exactly one purchase batch was generated...
        mock_generator_cls.return_value.generate_purchases.assert_called_once_with(1)
        # ...and the SAME DataFrame object was handed to both loaders.
        mock_relational_cls.return_value.load_purchases.assert_called_once_with(fake_purchases)
        mock_graph_cls.return_value.load_purchases.assert_called_once_with(fake_purchases)
        assert result is fake_purchases

    @patch("src.loaders.purchase_loader.PurchaseGenerator")
    @patch("src.loaders.purchase_loader.GraphLoader")
    @patch("src.loaders.purchase_loader.RelationalLoader")
    def test_load_purchases_to_postgres(self, mock_relational_cls, _mock_graph_cls, mock_generator_cls):
        """PostgreSQL must actually receive the generated purchases (this used
        to be a no-op: orders/order_items were never populated anywhere)."""
        fake_purchases = pd.DataFrame([
            {"order_id": "ORD-0001", "user_id": "U001", "order_date": "2024-01-01",
             "total_amount": 10.0, "items": []}
        ])
        mock_generator_cls.return_value.generate_purchases.return_value = fake_purchases

        generate_and_load_purchases(num_purchases=1)

        mock_relational_cls.return_value.load_purchases.assert_called_once()
        loaded_df = mock_relational_cls.return_value.load_purchases.call_args[0][0]
        assert loaded_df.equals(fake_purchases)

    @patch("src.loaders.purchase_loader.PurchaseGenerator")
    @patch("src.loaders.purchase_loader.GraphLoader")
    @patch("src.loaders.purchase_loader.RelationalLoader")
    def test_load_purchases_to_neo4j(self, _mock_relational_cls, mock_graph_cls, mock_generator_cls):
        fake_purchases = pd.DataFrame([
            {"order_id": "ORD-0001", "user_id": "U001", "order_date": "2024-01-01",
             "total_amount": 10.0, "items": []}
        ])
        mock_generator_cls.return_value.generate_purchases.return_value = fake_purchases

        generate_and_load_purchases(num_purchases=1)

        mock_graph_cls.return_value.load_purchases.assert_called_once()
        loaded_df = mock_graph_cls.return_value.load_purchases.call_args[0][0]
        assert loaded_df.equals(fake_purchases)

    @patch("src.loaders.purchase_loader.PurchaseGenerator")
    @patch("src.loaders.purchase_loader.GraphLoader")
    @patch("src.loaders.purchase_loader.RelationalLoader")
    def test_postgres_and_neo4j_receive_identical_data(self, mock_relational_cls, mock_graph_cls, mock_generator_cls):
        """Regression test: PostgreSQL and Neo4j used to be loaded from two
        independently-generated (and therefore potentially different)
        purchase batches. They must now be loaded from the exact same data."""
        fake_purchases = MagicMock(name="purchases_dataframe")
        fake_purchases.__len__.return_value = 5
        mock_generator_cls.return_value.generate_purchases.return_value = fake_purchases

        generate_and_load_purchases(num_purchases=5)

        relational_arg = mock_relational_cls.return_value.load_purchases.call_args[0][0]
        graph_arg = mock_graph_cls.return_value.load_purchases.call_args[0][0]
        assert relational_arg is fake_purchases
        assert graph_arg is fake_purchases
