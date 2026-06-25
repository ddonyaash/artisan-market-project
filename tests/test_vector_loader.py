"""Tests for VectorLoader."""

from unittest.mock import Mock, patch

import numpy as np

from src.loaders.vector_loader import VectorLoader


class TestVectorLoader:
    def setup_method(self):
        self.loader = VectorLoader()

    @patch("src.loaders.vector_loader.db")
    def test_create_vector_extension(self, mock_db):
        mock_cursor = Mock()
        mock_db.get_cursor.return_value.__enter__.return_value = mock_cursor
        self.loader.create_vector_extension()
        assert mock_cursor.execute.call_count >= 2

    @patch("src.loaders.vector_loader.db")
    def test_generate_embeddings(self, _mock_db):
        mock_products = Mock()
        mock_products.iterrows.return_value = [(0, Mock(ID="P001", NAME="Bowl", DESCRIPTION="desc", TAGS=["tag"]))]
        self.loader.parser.parse_products.return_value = mock_products

        with patch.object(self.loader.model, 'encode', return_value=np.random.rand(384)):
            self.loader.generate_embeddings()

    @patch("src.loaders.vector_loader.db")
    def test_store_embedding(self, mock_db):
        mock_cursor = Mock()
        mock_db.get_cursor.return_value.__enter__.return_value = mock_cursor
        embedding = np.random.rand(384)
        self.loader._store_embedding("P001", embedding)
        mock_cursor.execute.assert_called_once()
