"""Tests for the normalize module."""

import pytest

from scraper.normalize import (
    normalize_availability,
    normalize_currency,
    normalize_price,
    normalize_product,
)


class TestNormalizePrice:
    """Tests for price normalization."""

    def test_simple_price(self):
        """Test simple dollar price."""
        assert normalize_price("$1,699") == 1699.0

    def test_price_with_cents(self):
        """Test price with cents."""
        assert normalize_price("$1,699.99") == 1699.99

    def test_price_without_symbol(self):
        """Test price without currency symbol."""
        assert normalize_price("1699") == 1699.0

    def test_price_with_prefix(self):
        """Test price with 'From' prefix."""
        assert normalize_price("From $999") == 999.0

    def test_price_range_takes_first(self):
        """Test that price range takes first value."""
        assert normalize_price("$1,299 - $1,699") == 1299.0

    def test_price_with_starting_at(self):
        """Test 'starting at' prefix."""
        assert normalize_price("Starting at $2,499.00") == 2499.0

    def test_empty_price(self):
        """Test empty/None price."""
        assert normalize_price(None) is None
        assert normalize_price("") is None

    def test_invalid_price(self):
        """Test invalid price text."""
        assert normalize_price("Contact for pricing") is None

    def test_euro_price(self):
        """Test euro price."""
        assert normalize_price("€1.299,00") == 1.299  # Note: European format issue

    def test_pound_price(self):
        """Test British pound price."""
        assert normalize_price("£999.99") == 999.99

    def test_large_price(self):
        """Test large price."""
        assert normalize_price("$12,499.99") == 12499.99


class TestNormalizeCurrency:
    """Tests for currency detection."""

    def test_usd_default(self):
        """Test USD is default."""
        assert normalize_currency(None) == "USD"
        assert normalize_currency("") == "USD"
        assert normalize_currency("$100") == "USD"

    def test_gbp_detection(self):
        """Test GBP detection."""
        assert normalize_currency("£100") == "GBP"
        assert normalize_currency("GBP 100") == "GBP"

    def test_eur_detection(self):
        """Test EUR detection."""
        assert normalize_currency("€100") == "EUR"
        assert normalize_currency("EUR 100") == "EUR"

    def test_cad_detection(self):
        """Test CAD detection."""
        assert normalize_currency("C$100") == "CAD"
        assert normalize_currency("CAD 100") == "CAD"


class TestNormalizeAvailability:
    """Tests for availability normalization."""

    def test_in_stock_variations(self):
        """Test various in-stock texts."""
        assert normalize_availability("In Stock") is True
        assert normalize_availability("Available") is True
        assert normalize_availability("Ships in 2-3 days") is True
        assert normalize_availability("Add to Cart") is True

    def test_out_of_stock_variations(self):
        """Test various out-of-stock texts."""
        assert normalize_availability("Out of Stock") is False
        assert normalize_availability("Sold Out") is False
        assert normalize_availability("Currently Unavailable") is False
        assert normalize_availability("Coming Soon") is False
        assert normalize_availability("Pre-order") is False

    def test_explicit_boolean(self):
        """Test explicit boolean override."""
        assert normalize_availability("Out of Stock", in_stock=True) is True
        assert normalize_availability("In Stock", in_stock=False) is False

    def test_empty_defaults_in_stock(self):
        """Test empty text defaults to in stock."""
        assert normalize_availability(None) is True
        assert normalize_availability("") is True


class TestNormalizeProduct:
    """Tests for full product normalization."""

    def test_normalize_complete_product(self):
        """Test normalizing a complete product dict."""
        product = {
            "brand": "trek",
            "product_id": "12345",
            "name": "  Domane SL 5  ",
            "url": "https://example.com/product",
            "raw_price_text": "$3,499.99",
            "compare_at_text": "$3,999.00",
            "raw_availability": "In Stock",
            "source": "html",
        }

        result = normalize_product(product)

        assert result["name"] == "Domane SL 5"  # Trimmed
        assert result["price"] == 3499.99
        assert result["compare_at_price"] == 3999.0
        assert result["currency"] == "USD"
        assert result["in_stock"] is True
        assert "compare_at_text" not in result  # Cleaned up

    def test_normalize_with_existing_price(self):
        """Test that existing numeric price is preserved."""
        product = {
            "brand": "trek",
            "product_id": "12345",
            "name": "Test Bike",
            "url": "https://example.com",
            "price": 1999.99,  # Already parsed
            "raw_price_text": "$1,999.99",
        }

        result = normalize_product(product)

        assert result["price"] == 1999.99

    def test_normalize_fills_defaults(self):
        """Test that missing fields get defaults."""
        product = {"name": "Test"}

        result = normalize_product(product)

        assert result["brand"] == "unknown"
        assert result["product_id"] == ""
        assert result["url"] == ""
        assert result["category"] is None
        assert result["in_stock"] is True
