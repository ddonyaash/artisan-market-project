"""Load vector embeddings into pgvector."""

import numpy as np
from sentence_transformers import SentenceTransformer

from src.db.postgres_client import db
from src.utils.data_parser import DataParser


class VectorLoader:
    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self.model = SentenceTransformer(model_name)
        self.parser = DataParser()

    def create_vector_extension(self):
        """Enable pgvector extension and ensure the embeddings table exists.

        Note: the canonical schema for `product_embeddings` (column `embedding`,
        with a FK to `products`) lives in `PostgresConnection.create_tables()`.
        This method only needs to make sure pgvector is available and the table
        exists if `relational_loader` hasn't been run yet -- it must use the
        exact same column name/type, otherwise `_store_embedding` would fail
        with "column does not exist" when run standalone.
        """
        with db.get_cursor() as cursor:
            cursor.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS product_embeddings (
                    product_id VARCHAR(10) PRIMARY KEY,
                    embedding vector(384)  -- 384 dimensions for MiniLM
                );
            """)

    def generate_embeddings(self, batch_size: int = 50):
        """Generate and store embeddings for all products."""
        products = self.parser.parse_products()
        total = len(products)
        print(f" Generating embeddings for {total} products using all-MiniLM-L6-v2...")

        for idx, (_, product) in enumerate(products.iterrows()):
            text = f"{product['NAME']} {product['DESCRIPTION']} {product.get('TAGS', '')}"
            embedding = self.model.encode(text)

            self._store_embedding(product["ID"], embedding)

            if (idx + 1) % batch_size == 0:
                print(f"Processed {idx + 1}/{total} products...")

        print(f"Embeddings generated and stored for {total} products")

    def _store_embedding(self, product_id: str, embedding: np.ndarray):
        with db.get_cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO product_embeddings (product_id, embedding)
                VALUES (%s, %s)
                ON CONFLICT (product_id) DO UPDATE
                SET embedding = EXCLUDED.embedding;
                """,
                (product_id, embedding.tolist()),
            )

    def load_all(self):
        """Full pipeline for vector data."""
        print("Ensuring pgvector extension and table exist...")
        self.create_vector_extension()
        self.generate_embeddings()
        print("Vector data loading completed")


if __name__ == "__main__":
    VectorLoader().load_all()