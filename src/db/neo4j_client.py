"""Neo4j connection and utilities with transaction support."""

import logging
from contextlib import contextmanager
from typing import Any

from neo4j import GraphDatabase

from src.config import NEO4J_CONFIG

logger = logging.getLogger(__name__)


class Neo4jClient:
    def __init__(self):
        self.driver = GraphDatabase.driver(
            NEO4J_CONFIG["uri"],
            auth=(NEO4J_CONFIG["user"], NEO4J_CONFIG["password"])
        )

    def close(self):
        self.driver.close()

    @contextmanager
    def transaction(self):
        """Context manager for Neo4j transactions."""
        session = self.driver.session()
        try:
            yield session
        except Exception as e:
            logger.error(f"Neo4j transaction failed: {e}")
            raise
        finally:
            session.close()

    def create_constraints(self):
        """Create uniqueness constraints."""
        with self.driver.session() as session:
            session.run("CREATE CONSTRAINT user_id IF NOT EXISTS FOR (u:User) REQUIRE u.id IS UNIQUE")
            session.run("CREATE CONSTRAINT product_id IF NOT EXISTS FOR (p:Product) REQUIRE p.id IS UNIQUE")
            session.run("CREATE CONSTRAINT category_id IF NOT EXISTS FOR (c:Category) REQUIRE c.id IS UNIQUE")

    def execute_write(self, query: str, parameters: dict = None) -> list[dict[str, Any]]:
        """Execute a write query safely, returning materialized records.

        Records are converted to plain dicts *before* the session closes,
        since a Neo4j Result is a lazy cursor tied to its session/transaction
        -- consuming it after the session is closed would fail.
        """
        with self.transaction() as session:
            result = session.run(query, parameters or {})
            return [dict(record) for record in result]

    def execute_read(self, query: str, parameters: dict = None) -> list[dict[str, Any]]:
        """Execute read query and return results as list of dicts."""
        with self.driver.session() as session:
            result = session.run(query, parameters or {})
            return [dict(record) for record in result]


# Singleton instance
neo4j_client = Neo4jClient()
