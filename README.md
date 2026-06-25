# ArtisanMarket: A Polyglot Persistence Backend

## [Video Demonstration](https://www.youtube.com/watch?v=f2bTZrSecPM)


ArtisanMarket is a backend for an e-commerce platform specializing in handmade goods. It demonstrates a polyglot persistence architecture, combining relational, document, graph, and in-memory databases behind a single FastAPI service — each database chosen for what it does best, rather than forcing one engine to handle every access pattern.

![ArtisanMarket architecture: user, API, services, and all four databases](docs/architecture.png)

## Key Features

- **Polyglot persistence architecture**: PostgreSQL, MongoDB, Neo4j, and Redis, each owning a distinct part of the data model.
- **Transactional order processing**: cart checkout runs as a single PostgreSQL transaction — locking stock, validating availability, writing the order, and decrementing inventory atomically.
- **Hybrid search**: PostgreSQL `ILIKE` full-text search augmented by `pgvector` semantic search when results are sparse, with Redis-backed caching and hit-rate tracking.
- **Graph-based recommendations**: "also bought," "frequently bought together," personalized, and time-windowed trending recommendations, all derived from a Neo4j purchase graph.
- **Consistent purchase history**: synthetic purchase data is generated once and loaded identically into PostgreSQL and Neo4j, rather than being regenerated independently per database.
- **Flexible document models**: MongoDB stores reviews with nested comments, per-category product specifications, seller profiles, and user preference data.
- **Redis-backed sessions and rate limiting**: cart state (Hash + TTL), a fixed-window rate limiter, and a daily hot-products leaderboard (Sorted Set).

## Technology Stack

- **Backend**: Python 3.12, FastAPI
- **Databases**:
  - **PostgreSQL** — users, sellers, categories, products, orders, order_items
  - **pgvector** — 384-dimensional product embeddings for semantic search
  - **MongoDB** — reviews, product specs, seller profiles, user preferences
  - **Neo4j** — purchase graph powering the recommendation engine
  - **Redis** — caching, cart sessions, rate limiting, hot-products tracking
- **Infrastructure**: Docker & Docker Compose
- **Package management**: `uv`
- **Testing**: pytest, fakeredis, mongomock, httpx

## Database Architecture

Each database owns the part of the problem it's structurally suited for:

- **PostgreSQL** is the system of record for core business entities that need a strict schema, foreign keys, and ACID transactions — most notably order processing, which runs inside `SELECT ... FOR UPDATE` transactions to prevent overselling.
- **pgvector**, as a PostgreSQL extension, stores embeddings alongside the relational data they describe, so semantic search can join directly against `products` without crossing a database boundary.
- **MongoDB** holds content whose shape varies by category or grows organically — product specs differ field-by-field between a ceramic mug and a wool scarf; reviews carry an open-ended array of nested comments.
- **Redis** handles anything ephemeral or access-pattern-driven: cart state that should expire on its own, a counter that resets on a fixed schedule rather than sliding forever, and a leaderboard that's cheap to update on every page view.
- **Neo4j** models the user-product-category graph directly, so "find products frequently bought alongside this one" is a graph traversal instead of a self-join over an orders table.

## Getting Started

### Prerequisites

- Python 3.12 (required — `torch` and `sentence-transformers` in `uv.lock` only ship `cp312` wheels; 3.13 will fail to resolve)
- `uv`
- Docker

### Installation

1. **Clone the repository:**
   ```bash
   git clone <repository-url>
   cd artisan-market-project
   ```

2. **Set up the environment:**
   ```bash
   uv python install 3.12
   uv sync --frozen --extra dev
   ```

3. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   The defaults assume everything runs through `docker compose`, where the `app` container reaches the other services by name. Running commands from the host instead requires the host-mapped values noted in `.env.example` — PostgreSQL is published on host port `5433`, not `5432`.

4. **Launch database services:**
   ```bash
   docker compose up -d
   ```

### Running the Application

1. **Load initial data**, in order:

   ```bash
   uv run python -m src.loaders.relational_loader   # schema + categories/sellers/users/products
   uv run python -m src.loaders.document_loader      # MongoDB collections
   uv run python -m src.loaders.graph_loader          # Neo4j nodes + BELONGS_TO
   uv run python -m src.loaders.vector_loader         # product embeddings
   ```

   `vector_loader` downloads the `all-MiniLM-L6-v2` model on first run (internet access required once; cached afterward).

2. **Generate purchase history**

   Generates a synthetic purchase batch and loads the identical data into both PostgreSQL (`orders`/`order_items`) and Neo4j (`PURCHASED` relationships):

   ```bash
   uv run python -m src.loaders.purchase_loader
   ```

3. **Launch the API**

   ```bash
   uv run uvicorn src.api.main:app --reload --port 8000
   ```

   Interactive documentation is available at `http://127.0.0.1:8000/docs`.

4. **Run the demo script** (optional)

   ```bash
   uv run python interactive_test.py
   ```

   Exercises semantic search, filtered search, similar-products lookup, a full cart-to-checkout flow, graph-based recommendations, and search cache statistics end to end.

## API Overview

| Area | Endpoints |
|---|---|
| Search | `GET /api/search`, `/api/search/semantic`, `/api/search/similar/{product_id}`, `/api/search/cache-stats` |
| Products | `GET /api/products/hot` |
| Cart | `GET/POST/PUT/DELETE /api/cart/{user_id}/...`, `POST /api/cart/{user_id}/checkout` |
| Content | `GET /api/products/{product_id}/reviews`, `/api/products/{product_id}/specs`, `/api/sellers/{seller_id}/profile`, `/api/users/{user_id}/preferences` — read straight from MongoDB |
| Recommendations | `GET /api/recommendations/also-bought/{product_id}`, `/frequently-bought-together/{product_id}`, `/personalized/{user_id}`, `/trending` |

Full request/response schemas are available via the Swagger UI once the server is running.

## Testing

```bash
uv run pytest tests/ -m "not integration" -v   # unit tests only, no live infrastructure needed
uv run pytest tests/ -v                          # full suite, requires a populated docker-compose stack
uv run ruff check .                              # lint
```

The unit test suite runs against `fakeredis`, `mongomock`, and mocked Neo4j sessions/PostgreSQL cursors rather than live connections, so it completes in seconds and doesn't require Docker. A small number of integration tests, marked with `@pytest.mark.integration`, exercise the real stack end to end and require the data-loading steps above to have run first.

## Design Notes

- **Purchase history is generated once and shared.** `purchase_loader.py` produces a single DataFrame and passes it to both the PostgreSQL and Neo4j loaders, so the relational order history and the graph's purchase edges describe the same events rather than two independently-randomized datasets.
- **Rate limiting uses a fixed window.** The TTL on a rate-limit counter is set only when the counter is first created, not refreshed on every request — otherwise steady traffic would keep extending the window indefinitely and a blocked client would never recover.
- **Checkout is transactional.** `cart_service.convert_cart_to_order()` locks the relevant product rows, validates stock, and only clears the Redis cart after the PostgreSQL transaction commits successfully.

## Known Limitations

- Full-text search uses `ILIKE` rather than a `tsvector`/`GIN`-indexed column, so it doesn't exercise PostgreSQL's native text-ranking features.
- Synthetic purchase history is randomly generated and realistic-looking, but not intended to model genuine demand patterns.
