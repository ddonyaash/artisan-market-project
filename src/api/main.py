"""FastAPI application for ArtisanMarket.

Provides REST API for search, cart, and recommendations.
"""


from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from src.db.redis_client import redis_client
from src.services.cart_service import CartError, cart_service
from src.services.content_service import content_service
from src.services.recommendation_service import recommendation_service
from src.services.search_service import search_service

app = FastAPI(
    title="ArtisanMarket API",
    description="Polyglot Persistence E-commerce Backend",
    version="1.0.0",
)


class CartItem(BaseModel):
    product_id: str
    quantity: int = 1


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "ArtisanMarket"}


# ==================== Search Endpoints ====================


@app.get("/api/search")
async def search(
    q: str = Query(..., description="Search query"),
    category: str | None = None,
    max_price: float | None = None,
    limit: int = 10,
):
    """Hybrid full-text + semantic product search, with Redis caching."""
    results = search_service.full_text_search(q, category=category, max_price=max_price, limit=limit)
    return {"query": q, "results": results}


@app.get("/api/search/semantic")
async def semantic_search(
    q: str = Query(..., description="Search query"),
    category: str | None = None,
    max_price: float | None = None,
    limit: int = 8,
):
    results = search_service.semantic_search(q, category=category, max_price=max_price, top_k=limit)
    return {"query": q, "results": results}


@app.get("/api/search/similar/{product_id}")
async def similar_products(product_id: str, limit: int = 6):
    redis_client.record_product_view(product_id)
    results = search_service.find_similar_products(product_id, top_k=limit)
    return {"product_id": product_id, "similar_products": results}


@app.get("/api/search/cache-stats")
async def cache_stats():
    return search_service.get_cache_stats()


@app.get("/api/products/hot")
async def hot_products(limit: int = 10):
    """Most-viewed products today (Redis sorted set)."""
    return {
        "hot_products": [
            {"product_id": pid, "views": views}
            for pid, views in redis_client.get_hot_products(limit)
        ]
    }


# ==================== Cart Endpoints ====================


@app.get("/api/cart/{user_id}")
async def get_cart(user_id: str):
    return cart_service.get_cart(user_id)


@app.post("/api/cart/{user_id}/add")
async def add_to_cart(user_id: str, item: CartItem):
    cart_service.add_item(user_id, item.product_id, item.quantity)
    return cart_service.get_cart(user_id)


@app.delete("/api/cart/{user_id}/remove/{product_id}")
async def remove_from_cart(user_id: str, product_id: str):
    cart_service.remove_item(user_id, product_id)
    return cart_service.get_cart(user_id)


@app.put("/api/cart/{user_id}/update")
async def update_cart_item(user_id: str, item: CartItem):
    cart_service.update_quantity(user_id, item.product_id, item.quantity)
    return cart_service.get_cart(user_id)


@app.delete("/api/cart/{user_id}/clear")
async def clear_cart(user_id: str):
    cart_service.clear_cart(user_id)
    return {"status": "cleared"}


@app.post("/api/cart/{user_id}/checkout")
async def checkout(user_id: str):
    """Convert the current cart into a PostgreSQL order."""
    try:
        return cart_service.convert_cart_to_order(user_id)
    except CartError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


# ==================== Content Endpoints (MongoDB) ====================


@app.get("/api/products/{product_id}/reviews")
async def product_reviews(product_id: str, limit: int = 10, skip: int = 0):
    """Reviews for a product, most-helpful first, with nested comments."""
    return content_service.get_reviews(product_id, limit=limit, skip=skip)


@app.get("/api/products/{product_id}/specs")
async def product_specs(product_id: str):
    """Category-specific specification document for a product."""
    specs = content_service.get_product_specs(product_id)
    if specs is None:
        raise HTTPException(status_code=404, detail=f"No specs found for product {product_id}")
    return specs


@app.get("/api/sellers/{seller_id}/profile")
async def seller_profile(seller_id: str):
    """Rich seller profile: bio, portfolio, policies, social links."""
    profile = content_service.get_seller_profile(seller_id)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"No profile found for seller {seller_id}")
    return profile


@app.get("/api/users/{user_id}/preferences")
async def user_preferences(user_id: str):
    """Behavior/preference tracking document for a user."""
    prefs = content_service.get_user_preferences(user_id)
    if prefs is None:
        raise HTTPException(status_code=404, detail=f"No preferences found for user {user_id}")
    return prefs


# ==================== Recommendations ====================


@app.get("/api/recommendations/also-bought/{product_id}")
async def also_bought(product_id: str, limit: int = 6):
    results = recommendation_service.get_also_bought(product_id, limit=limit)
    return {"product_id": product_id, "also_bought": results}


@app.get("/api/recommendations/frequently-bought-together/{product_id}")
async def frequently_bought_together(product_id: str, limit: int = 5):
    results = recommendation_service.get_frequently_bought_together(product_id, limit=limit)
    return {
        "product_id": product_id,
        "frequently_bought_together": results,
    }


@app.get("/api/recommendations/personalized/{user_id}")
async def personalized(user_id: str, limit: int = 8):
    results = recommendation_service.get_personalized_recommendations(user_id, limit=limit)
    return {"user_id": user_id, "recommendations": results}


@app.get("/api/recommendations/trending")
async def trending(limit: int = 8):
    results = recommendation_service.get_trending_products(limit=limit)
    return {"trending": results}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
