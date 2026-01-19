"""Command-line interface for the price scraper."""

import asyncio
import logging
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from .config import BRAND_CONFIGS, get_brand_config
from .fetch import PlaywrightFetcher, ThrottledClient, save_failure_artifact
from .normalize import normalize_product
from .parse import extract_next_page, extract_product_links, parse_product
from .store import export_to_csv, get_latest_prices, init_db, save_products
from .utils import format_availability, format_price, setup_logging, truncate_string

app = typer.Typer(
    name="scraper",
    help="Price Intelligence Scraper for bike brand websites.",
)
console = Console()


async def scrape_brand_async(
    brand: str,
    max_pages: int = 5,
    max_products: int = 100,
) -> list[dict]:
    """Scrape products from a brand's website.

    Args:
        brand: Brand name (must be in BRAND_CONFIGS)
        max_pages: Maximum number of listing pages to crawl
        max_products: Maximum number of products to scrape

    Returns:
        List of normalized product dictionaries
    """
    config = get_brand_config(brand)
    logger = logging.getLogger("scraper")

    logger.info(f"Starting scrape for brand: {config.brand_name}")
    logger.info(f"Start URLs: {config.start_urls}")
    logger.info(f"Max pages: {max_pages}, Max products: {max_products}")

    # Choose fetcher based on config
    fetcher_class = PlaywrightFetcher if config.requires_js else ThrottledClient

    all_product_urls: set[str] = set()
    products: list[dict] = []

    async with fetcher_class() as fetcher:
        # Phase 1: Discover product URLs from listing pages
        pages_crawled = 0
        urls_to_crawl = list(config.start_urls)

        while urls_to_crawl and pages_crawled < max_pages:
            current_url = urls_to_crawl.pop(0)
            logger.info(f"Crawling listing page {pages_crawled + 1}: {current_url}")

            try:
                html = await fetcher.fetch(current_url, config.extra_headers)

                # Extract product links
                product_links = extract_product_links(
                    html,
                    config.base_url or current_url,
                    config,
                )

                new_links = set(product_links) - all_product_urls
                all_product_urls.update(new_links)
                logger.info(f"Found {len(new_links)} new product links")

                # Check for pagination
                next_page = extract_next_page(html, current_url, config)
                if next_page and next_page not in urls_to_crawl:
                    urls_to_crawl.append(next_page)
                    logger.debug(f"Found next page: {next_page}")

                pages_crawled += 1

            except Exception as e:
                logger.error(f"Failed to crawl listing page {current_url}: {e}")
                continue

        logger.info(f"Discovered {len(all_product_urls)} total product URLs")

        # Limit products to scrape
        product_urls = list(all_product_urls)[:max_products]

        # Phase 2: Scrape individual product pages
        for i, product_url in enumerate(product_urls, 1):
            logger.info(f"Scraping product {i}/{len(product_urls)}: {product_url}")

            try:
                html = await fetcher.fetch(product_url, config.extra_headers)

                product_data = parse_product(html, product_url, config)

                if product_data:
                    normalized = normalize_product(product_data)
                    products.append(normalized)
                    logger.debug(f"Parsed: {normalized['name']} @ {format_price(normalized.get('price'))}")
                else:
                    logger.warning(f"Failed to parse product at {product_url}")
                    save_failure_artifact(product_url, html, "Parse failed")

            except Exception as e:
                logger.error(f"Failed to scrape {product_url}: {e}")
                continue

    logger.info(f"Scraping complete. {len(products)} products collected.")
    return products


def scrape_brand(
    brand: str,
    max_pages: int = 5,
    max_products: int = 100,
) -> list[dict]:
    """Synchronous wrapper for scrape_brand_async."""
    return asyncio.run(scrape_brand_async(brand, max_pages, max_products))


@app.command()
def run(
    brand: str = typer.Argument(..., help="Brand name to scrape (e.g., 'trek', 'radpower')"),
    max_pages: int = typer.Option(5, "--max-pages", "-p", help="Maximum listing pages to crawl"),
    max_products: int = typer.Option(100, "--max-products", "-m", help="Maximum products to scrape"),
    log_level: str = typer.Option("INFO", "--log-level", "-l", help="Logging level"),
    save: bool = typer.Option(True, "--save/--no-save", help="Save results to database"),
):
    """Run the scraper for a specific brand."""
    setup_logging(level=log_level)

    # Validate brand
    if brand.lower() not in BRAND_CONFIGS:
        available = ", ".join(BRAND_CONFIGS.keys())
        console.print(f"[red]Unknown brand: {brand}[/red]")
        console.print(f"Available brands: {available}")
        raise typer.Exit(1)

    # Initialize database
    if save:
        init_db()

    # Run scraper
    console.print(f"\n[bold]Starting scrape for {brand}...[/bold]\n")

    try:
        products = scrape_brand(brand, max_pages, max_products)
    except Exception as e:
        console.print(f"[red]Scraping failed: {e}[/red]")
        raise typer.Exit(1)

    if not products:
        console.print("[yellow]No products found.[/yellow]")
        raise typer.Exit(0)

    # Display results
    table = Table(title=f"Scraped Products - {brand.upper()}")
    table.add_column("Name", max_width=40)
    table.add_column("Price", justify="right")
    table.add_column("Status")
    table.add_column("Source")

    for product in products[:20]:  # Show first 20
        table.add_row(
            truncate_string(product["name"], 40),
            format_price(product.get("price"), product.get("currency", "USD")),
            format_availability(product.get("in_stock", True)),
            product.get("source", "unknown"),
        )

    console.print(table)

    if len(products) > 20:
        console.print(f"\n[dim]... and {len(products) - 20} more products[/dim]")

    # Save to database
    if save:
        save_products(products)
        console.print(f"\n[green]Saved {len(products)} products to database.[/green]")

    console.print(f"\n[bold]Total: {len(products)} products scraped.[/bold]")


@app.command()
def export(
    brand: str = typer.Argument(..., help="Brand name to export"),
    out: Path = typer.Option(Path("export.csv"), "--out", "-o", help="Output CSV path"),
    latest: bool = typer.Option(True, "--latest/--all", help="Export only latest prices"),
):
    """Export scraped data to CSV."""
    setup_logging(level="WARNING")

    console.print(f"Exporting {brand} data to {out}...")

    try:
        export_to_csv(brand, out, latest_only=latest)
        console.print(f"[green]Export complete: {out}[/green]")
    except Exception as e:
        console.print(f"[red]Export failed: {e}[/red]")
        raise typer.Exit(1)


@app.command()
def latest(
    brand: str = typer.Argument(..., help="Brand name to show"),
    limit: int = typer.Option(20, "--limit", "-n", help="Number of products to show"),
):
    """Show latest scraped prices for a brand."""
    setup_logging(level="WARNING")

    products = get_latest_prices(brand, limit=limit)

    if not products:
        console.print(f"[yellow]No data found for brand: {brand}[/yellow]")
        raise typer.Exit(0)

    table = Table(title=f"Latest Prices - {brand.upper()}")
    table.add_column("Product ID", max_width=15)
    table.add_column("Name", max_width=35)
    table.add_column("Price", justify="right")
    table.add_column("Compare At", justify="right")
    table.add_column("Status")
    table.add_column("Scraped At")

    for product in products:
        compare_at = product.get("compare_at_price")
        table.add_row(
            truncate_string(product["product_id"], 15),
            truncate_string(product["name"], 35),
            format_price(product.get("price"), product.get("currency", "USD")),
            format_price(compare_at) if compare_at else "-",
            format_availability(product.get("in_stock", True)),
            product.get("scraped_at", "")[:16],
        )

    console.print(table)


@app.command()
def brands():
    """List available brand configurations."""
    table = Table(title="Available Brand Configurations")
    table.add_column("Brand")
    table.add_column("Start URLs")
    table.add_column("JS Required")

    for name, config in BRAND_CONFIGS.items():
        table.add_row(
            name,
            truncate_string(", ".join(config.start_urls), 50),
            "Yes" if config.requires_js else "No",
        )

    console.print(table)


@app.command()
def init():
    """Initialize the database."""
    init_db()
    console.print("[green]Database initialized successfully.[/green]")


def main():
    """Entry point for the CLI."""
    app()


if __name__ == "__main__":
    main()
