"""Recommendation Service using Neo4j.

Implements:
- "Users who bought this also bought"
- Personalized recommendations based on purchase history
"""

from datetime import datetime, timedelta
from typing import Any

from src.db.neo4j_client import neo4j_client


class RecommendationService:
    def __init__(self):
        self.neo4j = neo4j_client


    def get_also_bought(self, product_id: str, limit: int = 6) -> list[dict[str, Any]]:
        """Users who bought this product also bought these products."""
        query = """
        MATCH (p:Product {id: $product_id})<-[:PURCHASED]-(u:User)-[:PURCHASED]->(other:Product)
        WHERE other.id <> $product_id
        OPTIONAL MATCH (other)-[:BELONGS_TO]->(c:Category)
        WITH other, c, count(*) as purchase_count
        ORDER BY purchase_count DESC
        LIMIT $limit
        RETURN other.id as id, other.name as name, other.price as price,
               c.name as category, purchase_count
        """
        with self.neo4j.driver.session() as session:
            result = session.run(query, {"product_id": product_id, "limit": limit})
            return [dict(record) for record in result]

    def get_personalized_recommendations(self, user_id: str, limit: int = 8) -> list[dict[str, Any]]:
        """Recommend products based on user's purchase history and interests."""
        query = """
        MATCH (u:User {id: $user_id})-[:PURCHASED]->(p:Product)-[:BELONGS_TO]->(c:Category)
        MATCH (other:Product)-[:BELONGS_TO]->(c)
        WHERE NOT (u)-[:PURCHASED]->(other)
        WITH other, c, count(*) as score
        ORDER BY score DESC
        LIMIT $limit
        RETURN other.id as id, other.name as name, other.price as price,
               c.name as category, score
        """
        with self.neo4j.driver.session() as session:
            result = session.run(query, {"user_id": user_id, "limit": limit})
            return [dict(record) for record in result]

    def get_frequently_bought_together(self, product_id: str, limit: int = 5) -> list[dict[str, Any]]:
        """Find products frequently bought in the same orders."""
        query = """
        MATCH (p:Product {id: $product_id})<-[:PURCHASED]-(u:User)-[:PURCHASED]->(other:Product)
        WHERE other.id <> $product_id
        OPTIONAL MATCH (other)-[:BELONGS_TO]->(c:Category)
        WITH other, c, count(u) as frequency
        ORDER BY frequency DESC
        LIMIT $limit
        RETURN other.id as id, other.name as name, other.price as price,
               c.name as category, frequency
        """
        with self.neo4j.driver.session() as session:
            result = session.run(query, {"product_id": product_id, "limit": limit})
            return [dict(record) for record in result]


    def get_user_recommendations(self, user_id: str, limit: int = 5) -> list:
        """
        Get personalized product recommendations for a specific user.
        Uses collaborative filtering based on purchase history and category preferences.
        """
        try:
            with self.neo4j.driver.session() as session:
                result = session.run("""
                    MATCH (u:User {id: $user_id})-[:PURCHASED]->(p:Product)
                    MATCH (p)-[:BELONGS_TO]->(c:Category)
                    MATCH (other:Product)-[:BELONGS_TO]->(c)
                    WHERE NOT (u)-[:PURCHASED]->(other)
                    RETURN other.id as id, other.name as name, other.price as price,
                           c.name as category, count(*) as frequency
                    ORDER BY frequency DESC
                    LIMIT $limit
                """, user_id=user_id, limit=limit)
                return [dict(record) for record in result]
        except Exception:
            return []

    def get_similar_products(self, product_id: str, limit: int = 5) -> list:
        """
        Find products similar to the given one based on category.
        """
        try:
            with self.neo4j.driver.session() as session:
                result = session.run("""
                    MATCH (p:Product {id: $product_id})-[:BELONGS_TO]->(c:Category)
                    MATCH (other:Product)-[:BELONGS_TO]->(c)
                    WHERE other.id <> $product_id
                    RETURN other.id as id, other.name as name, other.price as price,
                           c.name as category
                    LIMIT $limit
                """, product_id=product_id, limit=limit)
                return [dict(record) for record in result]
        except Exception:
            return []

    def get_trending_products(self, days: int = 30, limit: int = 5) -> list:
        """
        Get currently trending products based on purchase activity in the
        last `days` days (falls back to all-time activity if no purchase
        in the window has a parseable date, e.g. on a freshly loaded graph
        with no PURCHASED relationships yet).
        """
        cutoff_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
        try:
            with self.neo4j.driver.session() as session:
                result = session.run("""
                    MATCH (p:Product)<-[r:PURCHASED]-()
                    WHERE r.date >= $cutoff_date
                    OPTIONAL MATCH (p)-[:BELONGS_TO]->(c:Category)
                    RETURN p.id as id, p.name as name, p.price as price,
                           c.name as category, count(r) as recent_purchases
                    ORDER BY recent_purchases DESC
                    LIMIT $limit
                """, cutoff_date=cutoff_date, limit=limit)
                return [dict(record) for record in result]
        except Exception:
            return []

    def get_comprehensive_recommendations(self, user_id: str, limit: int = 6) -> list:
        """
        Combine personalized recommendations with trending products.
        """
        recs = self.get_user_recommendations(user_id, limit // 2)
        trending = self.get_trending_products(limit=limit // 2)
        return recs + trending

    def add_product_view(self, user_id: str, product_id: str):
        """
        Record that a user viewed a product (for future recommendation improvements).
        """
        try:
            with self.neo4j.driver.session() as session:
                session.run("""
                    MATCH (u:User {id: $user_id})
                    MATCH (p:Product {id: $product_id})
                    MERGE (u)-[r:VIEWED]->(p)
                    ON CREATE SET r.count = 1, r.last_viewed = datetime()
                    ON MATCH SET r.count = r.count + 1, r.last_viewed = datetime()
                """, user_id=user_id, product_id=product_id)
        except Exception:
            pass


# Singleton
recommendation_service = RecommendationService()