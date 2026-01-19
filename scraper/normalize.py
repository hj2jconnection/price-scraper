"""Normalize and clean scraped data."""

import re
from typing import Optional


def normalize_price(price_text: Optional[str]) -> Optional[float]:
    """Extract numeric price from text.

    Examples:
        "$1,699.00" -> 1699.0
        "1699" -> 1699.0
        "From $999" -> 999.0
        "$1,299 - $1,699" -> 1299.0  (takes first price)
        None -> None
        "" -> None
    """
    if not price_text:
        return None

    # Remove common prefixes
    text = price_text.strip()
    text = re.sub(r"^(from|starting at|as low as)\s*", "", text, flags=re.IGNORECASE)

    # Find all price-like patterns
    # Matches: $1,234.56, 1234.56, 1,234, etc.
    matches = re.findall(r"[\$£€]?\s*([\d,]+\.?\d*)", text)

    if not matches:
        return None

    # Take the first match
    price_str = matches[0]

    # Remove commas and convert
    price_str = price_str.replace(",", "")

    try:
        return float(price_str)
    except ValueError:
        return None


def normalize_currency(text: Optional[str]) -> str:
    """Detect currency from text, defaulting to USD."""
    if not text:
        return "USD"

    if "£" in text or "GBP" in text.upper():
        return "GBP"
    if "€" in text or "EUR" in text.upper():
        return "EUR"
    if "CAD" in text.upper() or "C$" in text:
        return "CAD"

    return "USD"


def normalize_availability(
    raw_text: Optional[str],
    in_stock: Optional[bool] = None,
) -> bool:
    """Determine if product is in stock.

    Args:
        raw_text: Raw availability text from page
        in_stock: Explicit in_stock boolean if already parsed

    Returns:
        True if in stock, False otherwise
    """
    # If we have explicit boolean, use it
    if in_stock is not None:
        return in_stock

    if not raw_text:
        return True  # Default to in stock if unknown

    text = raw_text.lower()

    # Check for out of stock indicators
    out_of_stock_terms = [
        "out of stock",
        "sold out",
        "unavailable",
        "not available",
        "discontinued",
        "coming soon",
        "pre-order",
        "backorder",
    ]

    for term in out_of_stock_terms:
        if term in text:
            return False

    # Check for in stock indicators
    in_stock_terms = [
        "in stock",
        "available",
        "add to cart",
        "buy now",
        "ships",
    ]

    for term in in_stock_terms:
        if term in text:
            return True

    # Default to in stock
    return True


def normalize_product(product: dict) -> dict:
    """Normalize all fields of a product dict.

    Ensures consistent data types and formats.
    """
    # Normalize price from raw text if not already set
    if product.get("price") is None and product.get("raw_price_text"):
        product["price"] = normalize_price(product["raw_price_text"])
    elif product.get("price") is not None:
        # Ensure it's a float
        try:
            product["price"] = float(product["price"])
        except (ValueError, TypeError):
            product["price"] = normalize_price(str(product["price"]))

    # Normalize compare-at price
    if product.get("compare_at_price") is None and product.get("compare_at_text"):
        product["compare_at_price"] = normalize_price(product["compare_at_text"])
    elif product.get("compare_at_price") is not None:
        try:
            product["compare_at_price"] = float(product["compare_at_price"])
        except (ValueError, TypeError):
            product["compare_at_price"] = None

    # Clean up temporary field
    if "compare_at_text" in product:
        del product["compare_at_text"]

    # Normalize currency
    if not product.get("currency"):
        product["currency"] = normalize_currency(product.get("raw_price_text"))

    # Normalize availability
    product["in_stock"] = normalize_availability(
        product.get("raw_availability"),
        product.get("in_stock"),
    )

    # Clean up name
    if product.get("name"):
        product["name"] = product["name"].strip()

    # Ensure required fields exist
    product.setdefault("brand", "unknown")
    product.setdefault("product_id", "")
    product.setdefault("name", "")
    product.setdefault("url", "")
    product.setdefault("category", None)
    product.setdefault("raw_availability", None)
    product.setdefault("raw_price_text", None)
    product.setdefault("source", "unknown")
    product.setdefault("extra_json", None)

    return product
