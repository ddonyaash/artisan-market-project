"""Tests for RecommendationService."""

from unittest.mock import MagicMock

from src.services.recommendation_service import RecommendationService


class TestRecommendationService:
    def setup_method(self):
        self.service = RecommendationService()
        # `self.service.neo4j` is bound to the real singleton in __init__,
        # which already happened by the time any `@patch` decorator on the
        # module-level name would take effect. Replacing it directly here
        # is what actually intercepts `self.neo4j.driver.session()` calls.
        self.service.neo4j = MagicMock()
        self.user_id = "U001"
        self.product_id = "P001"

    def _mock_session_results(self, rows):
        mock_session = MagicMock()
        mock_result = MagicMock()
        mock_result.__iter__.return_value = rows
        mock_session.run.return_value = mock_result
        self.service.neo4j.driver.session.return_value.__enter__.return_value = mock_session
        return mock_session

    def test_get_also_bought(self):
        self._mock_session_results([{"id": "P002", "name": "Product 2", "price": 15.0, "purchase_count": 5}])

        results = self.service.get_also_bought(self.product_id, limit=5)
        assert isinstance(results, list)
        assert results[0]["id"] == "P002"

    def test_get_personalized_recommendations(self):
        self._mock_session_results([{"id": "P003", "name": "Product 3", "price": 25.0, "score": 3}])

        results = self.service.get_personalized_recommendations(self.user_id, limit=5)
        assert isinstance(results, list)
        assert results[0]["id"] == "P003"

    def test_get_frequently_bought_together(self):
        self._mock_session_results([{"id": "P004", "name": "Product 4", "price": 18.0, "frequency": 4}])

        results = self.service.get_frequently_bought_together(self.product_id, limit=5)
        assert isinstance(results, list)
        assert results[0]["id"] == "P004"

    def test_get_user_recommendations(self):
        self._mock_session_results([{"id": "P005", "name": "Product 5", "price": 22.0, "frequency": 3}])

        results = self.service.get_user_recommendations(self.user_id, limit=5)
        assert isinstance(results, list)
        assert results[0]["id"] == "P005"

    def test_get_user_recommendations_returns_empty_on_error(self):
        """Should degrade gracefully (not raise) if Neo4j errors out."""
        self.service.neo4j.driver.session.side_effect = RuntimeError("boom")
        results = self.service.get_user_recommendations(self.user_id, limit=5)
        assert results == []

    def test_get_similar_products(self):
        self._mock_session_results([{"id": "P006", "name": "Product 6", "price": 30.0}])

        results = self.service.get_similar_products(self.product_id, limit=5)
        assert isinstance(results, list)
        assert results[0]["id"] == "P006"

    def test_get_trending_products(self):
        mock_session = self._mock_session_results(
            [{"id": "P007", "name": "Product 7", "price": 12.0, "recent_purchases": 8}]
        )

        results = self.service.get_trending_products(days=30, limit=5)
        assert isinstance(results, list)
        assert results[0]["id"] == "P007"

        # Regression test: `days` used to be accepted but ignored entirely.
        call_kwargs = mock_session.run.call_args[1]
        assert "cutoff_date" in call_kwargs

    def test_get_comprehensive_recommendations(self):
        self._mock_session_results([{"id": "P008", "name": "Product 8", "price": 20.0, "frequency": 2}])

        results = self.service.get_comprehensive_recommendations(self.user_id, limit=6)
        assert isinstance(results, list)

    def test_add_product_view(self):
        mock_session = self._mock_session_results([])
        self.service.add_product_view(self.user_id, self.product_id)
        assert mock_session.run.called

    def test_add_product_view_swallows_errors(self):
        """Should not raise even if Neo4j is unavailable -- it's a best-effort write."""
        self.service.neo4j.driver.session.side_effect = RuntimeError("boom")
        self.service.add_product_view(self.user_id, self.product_id)  # must not raise
