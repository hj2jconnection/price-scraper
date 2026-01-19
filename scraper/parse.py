"""Parse product data from HTML and JSON-LD."""

import hashlib
import json
import logging
import re
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from .config import BrandConfig

logger = logging.getLogger(__name__)


def extract_json_ld(html: str) -> list[dict]:
    """Extract all JSON-LD scripts from HTML."""
    soup = BeautifulSoup(html, "html.parser")
    scripts = soup.find_all("script", type="application/ld+json")

    results = []
    for script in scripts:
        try:
            data = json.loads(script.string)
            if isinstance(data, list):
                results.extend(data)
            else:
                results.append(data)
        except (json.JSONDecodeError, TypeError) as e:
            logger.debug(f"Failed to parse JSON-LD: {e}")

    return results


def find_product_json_ld(json_ld_items: list[dict]) -> Optional[dict]:
    """Find Product schema from JSON-LD items."""
    for item in json_ld_items:
        item_type = item.get("@type", "")

        # Direct Product type
        if item_type == "Product":
            return item

        # Handle array of types
        if isinstance(item_type, list) and "Product" in item_type:
            return item

        # Check @graph for Product
        if "@graph" in item:
            for graph_item in item["@graph"]:
                graph_type = graph_item.get("@type", "")
                if graph_type == "Product" or (
                    isinstance(graph_type, list) and "Product" in graph_type
                ):
                    return graph_item

    return None


def parse_product_from_json_ld(
    json_ld: dict,
    url: str,
    brand_name: str,
) -> Optional[dict]:
    """Parse product data from JSON-LD Product schema."""
    try:
        name = json_ld.get("name", "")
        sku = json_ld.get("sku", "")

        # Get offers
        offers = json_ld.get("offers", {})
        if isinstance(offers, list):
            offers = offers[0] if offers else {}

        price = offers.get("price")
        price_currency = offers.get("priceCurrency", "USD")
        availability = offers.get("availability", "")

        # Normalize availability
        in_stock = "InStock" in availability or "instock" in availability.lower()

        # Generate product_id from SKU or URL hash
        if sku:
            product_id = str(sku)
        else:
            product_id = hashlib.md5(url.encode()).hexdigest()[:12]

        # Get category from breadcrumb if available
        category = None
        if "category" in json_ld:
            category = json_ld["category"]

        return {
            "brand": brand_name,
            "product_id": product_id,
            "name": name,
            "url": url,
            "category": category,
            "price": price,
            "currency": price_currency,
            "compare_at_price": None,  # Usually not in JSON-LD
            "in_stock": in_stock,
            "raw_availability": availability,
            "raw_price_text": str(price) if price else None,
            "source": "json",
            "extra_json": json.dumps(json_ld),
        }

    except Exception as e:
        logger.warning(f"Failed to parse JSON-LD product: {e}")
        return None


def parse_product_from_html(
    html: str,
    url: str,
    config: BrandConfig,
) -> Optional[dict]:
    """Parse product data from HTML using CSS selectors."""
    soup = BeautifulSoup(html, "html.parser")

    try:
        # Extract name
        name_elem = soup.select_one(config.name_selector)
        name = name_elem.get_text(strip=True) if name_elem else ""

        if not name:
            logger.warning(f"No product name found at {url}")
            return None

        # Extract price
        price_text = ""
        price_elem = soup.select_one(config.price_selector)
        if price_elem:
            price_text = price_elem.get_text(strip=True)

        # Extract compare-at price
        compare_at_text = None
        if config.compare_at_selector:
            compare_elem = soup.select_one(config.compare_at_selector)
            if compare_elem:
                compare_at_text = compare_elem.get_text(strip=True)

        # Extract availability
        availability_text = None
        in_stock = True  # Default to in stock if not found
        if config.availability_selector:
            avail_elem = soup.select_one(config.availability_selector)
            if avail_elem:
                availability_text = avail_elem.get_text(strip=True)
                in_stock = not any(
                    term in availability_text.lower()
                    for term in ["out of stock", "sold out", "unavailable"]
                )

        # Extract SKU
        sku = None
        if config.sku_selector:
            sku_elem = soup.select_one(config.sku_selector)
            if sku_elem:
                sku = sku_elem.get_text(strip=True) or sku_elem.get("content", "")

        # Generate product_id
        if sku:
            product_id = sku
        else:
            product_id = hashlib.md5(url.encode()).hexdigest()[:12]

        # Extract category
        category = None
        if config.category_selector:
            cat_elem = soup.select_one(config.category_selector)
            if cat_elem:
                category = cat_elem.get_text(strip=True)

        return {
            "brand": config.brand_name,
            "product_id": product_id,
            "name": name,
            "url": url,
            "category": category,
            "price": None,  # Will be normalized later
            "currency": "USD",
            "compare_at_price": None,
            "in_stock": in_stock,
            "raw_availability": availability_text,
            "raw_price_text": price_text,
            "compare_at_text": compare_at_text,
            "source": "html",
            "extra_json": None,
        }

    except Exception as e:
        logger.error(f"Failed to parse HTML product at {url}: {e}")
        return None


def parse_product(
    html: str,
    url: str,
    config: BrandConfig,
) -> Optional[dict]:
    """Parse product from HTML, combining JSON-LD and HTML data."""
    soup = BeautifulSoup(html, "html.parser")

    # Initialize result
    result = None
    json_ld_data = None

    # Try JSON-LD first if enabled (for name, availability, SKU)
    if config.use_json_ld:
        json_ld_items = extract_json_ld(html)
        product_ld = find_product_json_ld(json_ld_items)

        if product_ld:
            json_ld_data = product_ld
            result = parse_product_from_json_ld(product_ld, url, config.brand_name)

    # If no JSON-LD result, try HTML
    if not result:
        result = parse_product_from_html(html, url, config)
        if result:
            logger.debug(f"Parsed product from HTML: {result['name']}")
        return result

    # Enhance JSON-LD result with HTML data (price is often missing from JSON-LD)
    if result and (result.get("price") is None or result.get("raw_price_text") is None):
        # Try to get price from HTML
        price_selectors = [
            ".actual-price",
            "[class*='actual-price']",
            config.price_selector,
            "[class*='price']:not([class*='compare']):not([class*='was'])",
        ]

        for selector in price_selectors:
            try:
                price_elem = soup.select_one(selector)
                if price_elem:
                    price_text = price_elem.get_text(strip=True)
                    if price_text and "$" in price_text:
                        result["raw_price_text"] = price_text
                        result["source"] = "json+html"
                        logger.debug(f"Got price from HTML: {price_text}")
                        break
            except Exception:
                continue

    # Try to get better product name from page title or meta
    if result:
        # Check if name seems incomplete (single word)
        name = result.get("name", "")
        if name and " " not in name:
            # Try meta og:title
            og_title = soup.select_one("meta[property='og:title']")
            if og_title:
                og_name = og_title.get("content", "")
                if og_name and len(og_name) > len(name):
                    result["name"] = og_name.split("|")[0].strip()

            # Or try title tag
            if " " not in result["name"]:
                title = soup.select_one("title")
                if title:
                    title_text = title.get_text(strip=True)
                    # Usually format is "Product Name | Brand"
                    result["name"] = title_text.split("|")[0].strip()

    if result:
        logger.debug(f"Parsed product: {result['name']}")

    return result


def extract_product_links(
    html: str,
    base_url: str,
    config: BrandConfig,
) -> list[str]:
    """Extract product links from a listing page."""
    soup = BeautifulSoup(html, "html.parser")
    links = set()

    for elem in soup.select(config.product_link_selector):
        href = elem.get("href")
        if not href:
            continue

        # Resolve relative URLs
        full_url = urljoin(base_url, href)

        # Filter by pattern if specified
        if config.product_link_pattern:
            if not re.search(config.product_link_pattern, full_url):
                continue

        # Clean URL (remove query params and fragments for deduplication)
        parsed = urlparse(full_url)
        clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"

        links.add(clean_url)

    logger.info(f"Found {len(links)} product links on page")
    return list(links)


def extract_next_page(
    html: str,
    current_url: str,
    config: BrandConfig,
) -> Optional[str]:
    """Extract next page URL for pagination."""
    if not config.pagination_selector:
        return None

    soup = BeautifulSoup(html, "html.parser")
    next_elem = soup.select_one(config.pagination_selector)

    if not next_elem:
        return None

    href = next_elem.get("href")
    if not href:
        return None

    # Resolve relative URL
    base_url = config.base_url or current_url
    return urljoin(base_url, href)
