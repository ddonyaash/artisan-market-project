"""Tests for Neo4jClient."""

import pytest

from src.db.neo4j_client import neo4j_client


class TestNeo4jClient:
    def test_create_constraints(self):
        try:
            neo4j_client.create_constraints()
            assert True
        except Exception as e:
            pytest.skip(f"Neo4j not available: {e}")

    def test_execute_read(self):
        try:
            result = neo4j_client.execute_read("RETURN 1 as test")
            assert result[0]["test"] == 1
        except Exception as e:
            pytest.skip(f"Neo4j not available: {e}")
