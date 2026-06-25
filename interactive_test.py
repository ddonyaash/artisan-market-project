"""Interactive test script for ArtisanMarket.

Tests:
- Semantic search
- Similar products
- Shopping cart operations
- Cache statistics
"""

from rich.console import Console
from rich.table import Table

from src.services.cart_service import cart_service
from src.services.recommendation_service import recommendation_service
from src.services.search_service import search_service

console = Console()


def print_products(products: list, title: str = "Results"):
    if not products:
        console.print("[yellow]No products found.[/yellow]")
        return

    table = Table(title=title, show_header=True, header_style="bold magenta")
    table.add_column("ID", style="dim", width=10)
    table.add_column("Name", max_width=35)
    table.add_column("Category", width=18)
    table.add_column("Price", justify="right")
    table.add_column("Score", justify="right")

    for p in products:
        similarity = f"{p.get('similarity', p.get('score', 0)):.2f}" if 'similarity' in p or 'score' in p else "-"
        table.add_row(
            p.get("id", ""),
            p.get("name", ""),
            p.get("category_name", p.get("category", "N/A")),
            f"${float(p.get('price', 0)):.2f}",
            similarity
        )
    console.print(table)


def run_demo():
    console.print("\n[bold cyan]=== ArtisanMarket Original Implementation Demo ===[/bold cyan]\n")

    # 1. Semantic Search
    console.print("[bold green]1. Semantic Search[/bold green]")
    query = "something to decorate the living room"
    console.print(f"Query: '{query}'")
    results = search_service.semantic_search(query, top_k=5)
    print_products(results, "Semantic Search Results")

    # 2. Search with filters
    console.print("\n[bold green]2. Semantic Search with Filters[/bold green]")
    results = search_service.semantic_search("wooden kitchenware", category="Home & Kitchen", max_price=50, top_k=4)
    print_products(results, "Filtered Semantic Search")

    # 3. Similar products
    console.print("\n[bold green]3. Similar Products (More like this)[/bold green]")
    similar = search_service.find_similar_products("P001", top_k=4)
    print_products(similar, "Products similar to P001")

    # 4. Shopping Cart Demo
    console.print("\n[bold green]4. Shopping Cart Demo (User U001)[/bold green]")
    cart_service.clear_cart("U001")
    cart_service.add_item("U001", "P001", 2)
    cart_service.add_item("U001", "P005", 1)
    cart = cart_service.get_cart("U001")
    console.print(f"Cart items: {len(cart['items'])} | Total: ${cart['summary']['total_price']}")

    # 4b. Convert cart to order
    try:
        order = cart_service.convert_cart_to_order("U001")
        console.print(f"[green]Checked out order {order['order_id']} for ${order['total_amount']}[/green]")
    except Exception as e:
        console.print(f"[yellow]Checkout skipped: {e}[/yellow]")

    # 5. Recommendations
    console.print("\n[bold green]5. Recommendations from Neo4j[/bold green]")
    also_bought = recommendation_service.get_also_bought("P001", limit=4)
    if also_bought:
        print_products(also_bought, "Users who bought P001 also bought")
    else:
        console.print("[yellow]No purchase data yet. Run graph_loader first.[/yellow]")

    # 6. Cache stats
    console.print("\n[bold green]6. Cache Statistics[/bold green]")
    stats = search_service.get_cache_stats()
    console.print(stats)

    console.print("\n[bold cyan]=== Demo completed successfully ===[/bold cyan]")


if __name__ == "__main__":
    run_demo()
