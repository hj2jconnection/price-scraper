"""Tests for the parse module."""

from pathlib import Path

import pytest

from scraper.config import BrandConfig
from scraper.parse import (
    extract_json_ld,
    extract_next_page,
    extract_product_links,
    find_product_json_ld,
    parse_product,
    parse_product_from_html,
    parse_product_from_json_ld,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def product_html():
    """Load product page HTML fixture."""
    return (FIXTURES_DIR / "product_page.html").read_text()


@pytest.fixture
def listing_html():
    """Load listing page HTML fixture."""
    return (FIXTURES_DIR / "listing_page.html").read_text()


@pytest.fixture
def trek_config():
    """Trek brand configuration for testing."""
    return BrandConfig(
        brand_name="trek",
        start_urls=["https://www.trekbikes.com/us/en_US/bikes/c/B100/"],
        base_url="https://www.trekbikes.com",
        product_link_selector="a.product-tile__link",
        product_link_pattern=r"/bikes/[^/]+/[^/]+/p/\d+",
        pagination_selector="a.pagination__link--next",
        name_selector="h1.buying-zone__title",
        price_selector=".buying-zone__price .price",
        sku_selector="[itemprop='sku']",
        use_json_ld=True,
    )


class TestJsonLdExtraction:
    """Tests for JSON-LD extraction."""

    def test_extract_json_ld_finds_product(self, product_html):
        """Test that JSON-LD is extracted from product page."""
        items = extract_json_ld(product_html)
        assert len(items) == 1
        assert items[0]["@type"] == "Product"
        assert items[0]["name"] == "Domane SL 5"

    def test_find_product_json_ld(self, product_html):
        """Test finding Product type in JSON-LD items."""
        items = extract_json_ld(product_html)
        product = find_product_json_ld(items)

        assert product is not None
        assert product["name"] == "Domane SL 5"
        assert product["sku"] == "TREC-DS5-2024"

    def test_parse_product_from_json_ld(self, product_html):
        """Test parsing product data from JSON-LD."""
        items = extract_json_ld(product_html)
        product_ld = find_product_json_ld(items)

        result = parse_product_from_json_ld(
            product_ld,
            url="https://example.com/product/123",
            brand_name="trek",
        )

        assert result is not None
        assert result["name"] == "Domane SL 5"
        assert result["product_id"] == "TREC-DS5-2024"
        assert result["price"] == "3499.99"  # String from JSON
        assert result["currency"] == "USD"
        assert result["in_stock"] is True
        assert result["source"] == "json"


class TestHtmlParsing:
    """Tests for HTML parsing."""

    def test_parse_product_from_html(self, product_html, trek_config):
        """Test parsing product data from HTML selectors."""
        result = parse_product_from_html(
            product_html,
            url="https://example.com/product/123",
            config=trek_config,
        )

        assert result is not None
        assert result["name"] == "Domane SL 5"
        assert result["product_id"] == "TREC-DS5-2024"
        assert result["raw_price_text"] == "$3,499.99"
        assert result["source"] == "html"

    def test_parse_product_prefers_json_ld(self, product_html, trek_config):
        """Test that JSON-LD is preferred over HTML when enabled."""
        result = parse_product(
            product_html,
            url="https://example.com/product/123",
            config=trek_config,
        )

        assert result is not None
        assert result["source"] == "json"


class TestProductLinks:
    """Tests for product link extraction."""

    def test_extract_product_links(self, listing_html, trek_config):
        """Test extracting product links from listing page."""
        links = extract_product_links(
            listing_html,
            base_url="https://www.trekbikes.com",
            config=trek_config,
        )

        assert len(links) == 3
        assert "https://www.trekbikes.com/bikes/road/domane-sl-5/p/12345" in links
        assert "https://www.trekbikes.com/bikes/road/emonda-sl-6/p/12346" in links
        assert "https://www.trekbikes.com/bikes/road/madone-slr/p/12347" in links

    def test_extract_next_page(self, listing_html, trek_config):
        """Test extracting next page URL."""
        next_url = extract_next_page(
            listing_html,
            current_url="https://www.trekbikes.com/bikes/road?page=2",
            config=trek_config,
        )

        assert next_url == "https://www.trekbikes.com/bikes/road?page=3"
