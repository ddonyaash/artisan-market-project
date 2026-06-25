"""PostgreSQL connection and utilities."""

import logging
from contextlib import contextmanager

import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from src.config import POSTGRES_CONFIG

Base = declarative_base()
logger = logging.getLogger(__name__)


class PostgresConnection:
    def __init__(self):
        self.config = POSTGRES_CONFIG
        self._engine = None
        self._session_factory = None
        self._pool = None

    @property
    def engine(self):
        if not self._engine:
            db_url = (
                f"postgresql://{self.config['user']}:{self.config['password']}@"
                f"{self.config['host']}:{self.config['port']}/{self.config['database']}"
            )
            self._engine = create_engine(
                db_url,
                pool_size=10,
                max_overflow=20,
                pool_pre_ping=True,
                echo=False
            )
        return self._engine

    @property
    def session_factory(self):
        if not self._session_factory:
            self._session_factory = sessionmaker(bind=self.engine)
        return self._session_factory

    @property
    def pool(self):
        """Thread-safe connection pool for raw psycopg2 usage."""
        if not self._pool:
            self._pool = ThreadedConnectionPool(
                minconn=2,
                maxconn=15,
                **self.config
            )
        return self._pool

    @contextmanager
    def get_cursor(self):
        """Get a database cursor (uses connection from pool when possible)."""
        conn = psycopg2.connect(**self.config)
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                yield cursor
                conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            conn.close()

    @contextmanager
    def transaction(self):
        """Context manager for explicit transactions with automatic commit/rollback."""
        conn = self.pool.getconn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                yield cursor
                conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error(f"Transaction failed: {e}")
            raise
        finally:
            self.pool.putconn(conn)

    def create_tables(self):
        """Create all required tables with proper constraints and indexes."""
        with self.get_cursor() as cursor:
            # Enable pgvector extension
            cursor.execute("CREATE EXTENSION IF NOT EXISTS vector;")

            # Categories
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS categories (
                    id VARCHAR(10) PRIMARY KEY,
                    name VARCHAR(100) NOT NULL,
                    description TEXT
                );
            """)

            # Sellers
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sellers (
                    id VARCHAR(10) PRIMARY KEY,
                    name VARCHAR(150) NOT NULL,
                    specialty VARCHAR(100),
                    rating DECIMAL(3,2) DEFAULT 0.0,
                    joined DATE
                );
            """)

            # Users
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id VARCHAR(10) PRIMARY KEY,
                    name VARCHAR(100) NOT NULL,
                    email VARCHAR(150) UNIQUE,
                    join_date DATE,
                    location VARCHAR(100),
                    interests TEXT
                );
            """)

            # Products (core table)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id VARCHAR(10) PRIMARY KEY,
                    name VARCHAR(200) NOT NULL,
                    category_id VARCHAR(10) REFERENCES categories(id),
                    price DECIMAL(10,2) NOT NULL,
                    seller_id VARCHAR(10) REFERENCES sellers(id),
                    description TEXT,
                    tags TEXT,
                    stock INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)

            # Orders
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    id VARCHAR(20) PRIMARY KEY,
                    user_id VARCHAR(10) REFERENCES users(id),
                    order_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    total_amount DECIMAL(10,2),
                    status VARCHAR(20) DEFAULT 'completed'
                );
            """)

            # Order items
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS order_items (
                    id SERIAL PRIMARY KEY,
                    order_id VARCHAR(20) REFERENCES orders(id),
                    product_id VARCHAR(10) REFERENCES products(id),
                    quantity INTEGER NOT NULL,
                    unit_price DECIMAL(10,2) NOT NULL
                );
            """)

            # Product embeddings for semantic search (pgvector)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS product_embeddings (
                    product_id VARCHAR(10) PRIMARY KEY REFERENCES products(id),
                    embedding vector(384)
                );
            """)

            # Indexes for performance
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_products_category ON products(category_id);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_products_seller ON products(seller_id);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_products_price ON products(price);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_order_items_product ON order_items(product_id);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_join_date ON users(join_date);")

            print("✅ All PostgreSQL tables, constraints and indexes created successfully.")

# Singleton instance
db = PostgresConnection()
