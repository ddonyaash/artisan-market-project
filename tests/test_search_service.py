"""Tests for SearchService.

`search_service` methods reference the `db` and `redis_client` module-level
singletons directly (not via `self.db`/`self.redis`), so patching
`src.services.search_service.db` / `...redis_client` correctly intercepts
every call made during a test -- no need to reach into the instance.
"""

from unittest.mock import MagicMock, patch

import numpy as np

from src.services.search_service import SearchService


class TestSearchService:
    def setup_method(self):
        self.service = SearchService()
        # Avoid depending on the real sentence-transformers model weights.
        self.service.model = MagicMock()
        self.service.model.encode.return_value = np.zeros(384)

    def test_generate_cache_key_is_deterministic(self):
        key_a = self.service._generate_cache_key("wooden bowl", {"category": "Home", "limit": 10})
        key_b = self.service._generate_cache_key("wooden bowl", {"category": "Home", "limit": 10})
        assert key_a == key_b

    def test_generate_cache_key_differs_for_different_filters(self):
        key_a = self.service._generate_cache_key("wooden bowl", {"category": "Home"})
        key_b = self.service._generate_cache_key("wooden bowl", {"category": "Fashion"})
        assert key_a != key_b

    # ---------------- search_products (ILIKE + cache) ----------------

    @patch("src.services.search_service.redis_client")
    def test_search_products_cache_hit_skips_db(self, mock_redis):
        mock_redis.get_json.return_value = [{"id": "P001", "name": "Bowl"}]

        with patch("src.services.search_service.db") as mock_db:
            results = self.service.search_products("bowl")
            mock_db.get_cursor.assert_not_called()

        assert results == [{"id": "P001", "name": "Bowl"}]
        assert self.service.cache_hit_count == 1
        assert self.service.cache_miss_count == 0

    @patch("src.services.search_service.db")
    @patch("src.services.search_service.redis_client")
    def test_search_products_cache_miss_queries_db_and_caches(self, mock_redis, mock_db):
        mock_redis.get_json.return_value = None
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [{"id": "P001", "name": "Bowl", "price": 10.0}]
        mock_db.get_cursor.return_value.__enter__.return_value = mock_cursor

        results = self.service.search_products("bowl", category="Home", max_price=50.0, limit=5)

        assert results == [{"id": "P001", "name": "Bowl", "price": 10.0}]
        assert self.service.cache_miss_count == 1
        mock_redis.set_json.assert_called_once()
        # category + max_price filters should have been appended as query params
        sql_args = mock_cursor.execute.call_args[0]
        assert "Home" in sql_args[1]
        assert 50.0 in sql_args[1]

    # ---------------- semantic_search ----------------

    def test_semantic_search_empty_query_returns_empty(self):
        assert self.service.semantic_search("") == []
        assert self.service.semantic_search(" a") == []

    @patch("src.services.search_service.redis_client")
    def test_semantic_search_cache_hit(self, mock_redis):
        mock_redis.get_json.return_value = [{"id": "P002"}]
        results = self.service.semantic_search("ceramic mug")
        assert results == [{"id": "P002"}]
        assert self.service.cache_hit_count == 1

    @patch("src.services.search_service.db")
    @patch("src.services.search_service.redis_client")
    def test_semantic_search_cache_miss_uses_embedding(self, mock_redis, mock_db):
        mock_redis.get_json.return_value = None
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [{"id": "P003", "similarity": 0.9}]
        mock_db.get_cursor.return_value.__enter__.return_value = mock_cursor

        results = self.service.semantic_search("ceramic mug", top_k=5)

        assert results == [{"id": "P003", "similarity": 0.9}]
        self.service.model.encode.assert_called_once_with("ceramic mug")
        mock_redis.set_json.assert_called_once()

    @patch("src.services.search_service.db")
    @patch("src.services.search_service.redis_client")
    def test_semantic_search_degrades_to_empty_list_on_db_error(self, mock_redis, mock_db):
        """pgvector might not be set up yet -- should not raise, just return []."""
        mock_redis.get_json.return_value = None
        mock_db.get_cursor.side_effect = RuntimeError("no such table: product_embeddings")

        results = self.service.semantic_search("ceramic mug")
        assert results == []

    # ---------------- find_similar_products ----------------

    @patch("src.services.search_service.redis_client")
    def test_find_similar_products_cache_hit(self, mock_redis):
        mock_redis.get_json.return_value = [{"id": "P004"}]
        with patch("src.services.search_service.db") as mock_db:
            results = self.service.find_similar_products("P001")
            mock_db.get_cursor.assert_not_called()
        assert results == [{"id": "P004"}]

    @patch("src.services.search_service.db")
    @patch("src.services.search_service.redis_client")
    def test_find_similar_products_no_embedding_returns_empty(self, mock_redis, mock_db):
        mock_redis.get_json.return_value = None
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = None
        mock_db.get_cursor.return_value.__enter__.return_value = mock_cursor

        results = self.service.find_similar_products("P001")
        assert results == []

    @patch("src.services.search_service.db")
    @patch("src.services.search_service.redis_client")
    def test_find_similar_products_returns_and_caches_results(self, mock_redis, mock_db):
        mock_redis.get_json.return_value = None
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = {"embedding": [0.1, 0.2, 0.3]}
        mock_cursor.fetchall.return_value = [{"id": "P005", "similarity": 0.8}]
        mock_db.get_cursor.return_value.__enter__.return_value = mock_cursor

        results = self.service.find_similar_products("P001", top_k=3)

        assert results == [{"id": "P005", "similarity": 0.8}]
        mock_redis.set_json.assert_called_once()

    # ---------------- full_text_search (hybrid) ----------------

    def test_full_text_search_empty_query_returns_empty(self):
        assert self.service.full_text_search("") == []

    @patch("src.services.search_service.db")
    @patch("src.services.search_service.redis_client")
    def test_full_text_search_returns_ilike_matches_without_semantic(self, mock_redis, mock_db):
        mock_redis.get_json.return_value = None
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            {"id": "P001", "name": "Bowl", "price": 10.0, "description": "d", "category_name": "Home", "seller_name": "S"}
        ]
        mock_db.get_cursor.return_value.__enter__.return_value = mock_cursor

        # Exactly `limit` full-text results -> semantic augmentation is skipped.
        results = self.service.full_text_search("bowl", limit=1, use_semantic=True)

        assert len(results) == 1
        assert results[0]["source"] == "full_text"

    @patch("src.services.search_service.db")
    @patch("src.services.search_service.redis_client")
    def test_full_text_search_deduplicates_semantic_results(self, mock_redis, mock_db):
        mock_redis.get_json.return_value = None
        mock_cursor = MagicMock()
        # Full-text finds only P001; fewer than `limit`, so semantic search will run too.
        mock_cursor.fetchall.return_value = [
            {"id": "P001", "name": "Bowl", "price": 10.0, "description": "d", "category_name": "Home", "seller_name": "S"}
        ]
        mock_db.get_cursor.return_value.__enter__.return_value = mock_cursor

        with patch.object(self.service, "semantic_search") as mock_semantic:
            mock_semantic.return_value = [
                {"id": "P001", "name": "Bowl"},  # duplicate of the full-text hit -> must be dropped
                {"id": "P002", "name": "Mug"},
            ]
            results = self.service.full_text_search("bowl", limit=5, use_semantic=True)

        ids = [r["id"] for r in results]
        assert ids.count("P001") == 1
        assert "P002" in ids

    @patch("src.services.search_service.db")
    @patch("src.services.search_service.redis_client")
    def test_full_text_search_handles_db_error_gracefully(self, mock_redis, mock_db):
        mock_redis.get_json.return_value = None
        mock_db.get_cursor.side_effect = RuntimeError("db down")

        with patch.object(self.service, "semantic_search", return_value=[]):
            results = self.service.full_text_search("bowl")

        assert results == []

    # ---------------- cache stats ----------------

    def test_get_cache_stats_no_requests(self):
        stats = self.service.get_cache_stats()
        assert stats == {"hits": 0, "misses": 0, "hit_rate_percent": 0.0, "total_requests": 0}

    def test_get_cache_stats_computes_hit_rate(self):
        self.service.cache_hit_count = 3
        self.service.cache_miss_count = 1
        stats = self.service.get_cache_stats()
        assert stats["hit_rate_percent"] == 75.0
        assert stats["total_requests"] == 4
