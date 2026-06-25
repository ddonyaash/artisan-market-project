"""Search service for ArtisanMarket.

Provides full-text search, semantic search (pgvector), caching in Redis,
and hybrid search capabilities.
"""

import hashlib
import json
from typing import Any

from sentence_transformers import SentenceTransformer

from src.db.postgres_client import db
from src.db.redis_client import redis_client


class SearchService:
    def __init__(self):
        self.model = SentenceTransformer("all-MiniLM-L6-v2")
        self.cache_ttl = 3600
        self.cache_hit_count = 0
        self.cache_miss_count = 0

    def _generate_cache_key(self, query: str, filters: dict) -> str:
        """Generate consistent cache key from query + filters."""
        key_data = f"{query}:{json.dumps(filters, sort_keys=True)}"
        return f"search:{hashlib.md5(key_data.encode()).hexdigest()}"

    def search_products(
        self,
        query: str,
        category: str | None = None,
        max_price: float | None = None,
        limit: int = 10
    ) -> list[dict[str, Any]]:
        """Full-text search with optional filters + Redis caching."""
        filters = {"category": category, "max_price": max_price, "limit": limit}
        cache_key = self._generate_cache_key(query, filters)

        cached = redis_client.get_json(cache_key)
        if cached:
            self.cache_hit_count += 1
            return cached

        self.cache_miss_count += 1

        sql = """
            SELECT p.id, p.name, p.price, p.description,
                   c.name as category_name, s.name as seller_name
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            LEFT JOIN sellers s ON p.seller_id = s.id
            WHERE (p.name ILIKE %s OR p.description ILIKE %s OR p.tags ILIKE %s)
        """
        params = [f"%{query}%", f"%{query}%", f"%{query}%"]

        if category:
            sql += " AND c.name = %s"
            params.append(category)
        if max_price:
            sql += " AND p.price <= %s"
            params.append(max_price)

        sql += " ORDER BY p.price ASC LIMIT %s"
        params.append(limit)

        with db.get_cursor() as cursor:
            cursor.execute(sql, params)
            results = [dict(row) for row in cursor.fetchall()]

        redis_client.set_json(cache_key, results, self.cache_ttl)
        return results

    def semantic_search(
        self,
        query: str,
        category: str | None = None,
        max_price: float | None = None,
        top_k: int = 8
    ) -> list[dict[str, Any]]:
        """Semantic similarity search using pgvector with robust error handling."""
        if not query or len(query.strip()) < 2:
            return []

        filters = {"category": category, "max_price": max_price, "top_k": top_k}
        cache_key = f"semantic:{self._generate_cache_key(query, filters)}"

        try:
            cached = redis_client.get_json(cache_key)
            if cached:
                self.cache_hit_count += 1
                return cached

            self.cache_miss_count += 1

            query_embedding = self.model.encode(query)

            sql = """
                SELECT p.id, p.name, p.price,
                       c.name as category_name,
                       1 - (pe.embedding <=> %s::vector) as similarity
                FROM products p
                JOIN product_embeddings pe ON p.id = pe.product_id
                LEFT JOIN categories c ON p.category_id = c.id
                WHERE 1=1
            """
            params = [query_embedding.tolist()]

            if category:
                sql += " AND c.name = %s"
                params.append(category)
            if max_price:
                sql += " AND p.price <= %s"
                params.append(max_price)

            sql += " ORDER BY pe.embedding <=> %s::vector LIMIT %s"
            params.extend([query_embedding.tolist(), top_k])

            with db.get_cursor() as cursor:
                cursor.execute(sql, params)
                results = [dict(row) for row in cursor.fetchall()]

            redis_client.set_json(cache_key, results, self.cache_ttl)
            return results

        except Exception as e:
            print(f"[SearchService] Semantic search error: {str(e)[:200]}")
            return []

    def find_similar_products(self, product_id: str, top_k: int = 6) -> list[dict[str, Any]]:
        """More like this - find similar products by embedding."""
        cache_key = f"similar:{product_id}:{top_k}"
        cached = redis_client.get_json(cache_key)
        if cached:
            return cached

        with db.get_cursor() as cursor:
            cursor.execute(
                "SELECT embedding FROM product_embeddings WHERE product_id = %s",
                (product_id,)
            )
            row = cursor.fetchone()
            if not row or not row.get("embedding"):
                return []

            target_emb = row["embedding"]

            cursor.execute(
                """
                SELECT p.id, p.name, p.price, c.name as category_name,
                       1 - (pe.embedding <=> %s::vector) as similarity
                FROM products p
                JOIN product_embeddings pe ON p.id = pe.product_id
                LEFT JOIN categories c ON p.category_id = c.id
                WHERE p.id != %s
                ORDER BY pe.embedding <=> %s::vector
                LIMIT %s
                """,
                (target_emb, product_id, target_emb, top_k)
            )
            results = [dict(row) for row in cursor.fetchall()]

        redis_client.set_json(cache_key, results, self.cache_ttl)
        return results

    def full_text_search(
        self,
        query: str,
        category: str | None = None,
        max_price: float | None = None,
        limit: int = 10,
        use_semantic: bool = True
    ) -> list[dict[str, Any]]:
        """
        Hybrid full-text + semantic search.

        1. Performs PostgreSQL ILIKE search on name, description and tags.
        2. Augments results with semantic search (if enabled and needed).
        3. Deduplicates results and returns top matches.
        """
        if not query or len(query.strip()) < 2:
            return []

        results = []
        seen_ids = set()

        # 1. Full-text search via PostgreSQL
        try:
            sql = """
                SELECT p.id, p.name, p.price, p.description,
                       c.name as category_name, s.name as seller_name
                FROM products p
                LEFT JOIN categories c ON p.category_id = c.id
                LEFT JOIN sellers s ON p.seller_id = s.id
                WHERE (p.name ILIKE %s OR p.description ILIKE %s OR p.tags ILIKE %s)
            """
            params = [f"%{query}%", f"%{query}%", f"%{query}%"]

            if category:
                sql += " AND c.name = %s"
                params.append(category)
            if max_price:
                sql += " AND p.price <= %s"
                params.append(max_price)

            sql += " ORDER BY p.price ASC LIMIT %s"
            params.append(limit)

            with db.get_cursor() as cursor:
                cursor.execute(sql, params)
                for row in cursor.fetchall():
                    if row["id"] not in seen_ids:
                        results.append({
                            "id": row["id"],
                            "name": row["name"],
                            "price": float(row["price"]),
                            "description": row.get("description"),
                            "category_name": row.get("category_name"),
                            "seller_name": row.get("seller_name"),
                            "score": 1.0,
                            "source": "full_text"
                        })
                        seen_ids.add(row["id"])
        except Exception as e:
            print(f"[SearchService] Full-text search error: {str(e)[:200]}")

        # 2. Augment with semantic search
        if use_semantic and len(results) < limit:
            try:
                semantic_results = self.semantic_search(
                    query,
                    category=category,
                    max_price=max_price,
                    top_k=limit
                )
                for item in semantic_results:
                    if item["id"] not in seen_ids:
                        item["source"] = "semantic"
                        results.append(item)
                        seen_ids.add(item["id"])
            except Exception as e:
                print(f"[SearchService] Semantic augmentation error: {str(e)[:200]}")

        return results[:limit]

    def get_cache_stats(self) -> dict[str, Any]:
        total = self.cache_hit_count + self.cache_miss_count
        hit_rate = (self.cache_hit_count / total * 100) if total > 0 else 0.0
        return {
            "hits": self.cache_hit_count,
            "misses": self.cache_miss_count,
            "hit_rate_percent": round(hit_rate, 1),
            "total_requests": total
        }


# Singleton instance
search_service = SearchService()
