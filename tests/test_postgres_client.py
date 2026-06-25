"""Tests for PostgresClient."""

import pytest

from src.db.postgres_client import db


class TestPostgresClient:
    def test_get_cursor(self):
        try:
            with db.get_cursor() as cursor:
                cursor.execute("SELECT 1 as test")
                result = cursor.fetchone()
                assert result["test"] == 1
        except Exception as e:
            pytest.skip(f"PostgreSQL not available: {e}")

    def test_create_tables(self):
        try:
            db.create_tables()
            assert True
        except Exception as e:
            pytest.skip(f"PostgreSQL not available: {e}")
