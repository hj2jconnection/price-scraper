"""Brand configuration for scraping."""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class BrandConfig:
    """Configuration for a brand's website scraping."""

    brand_name: str
    start_urls: list[str]

    # Product discovery
    product_link_selector: str = "a[href*='/bikes/']"
    product_link_pattern: Optional[str] = None  # Regex pattern to filter links

    # Pagination
    pagination_selector: Optional[str] = None  # CSS selector for next page link
    pagination_param: Optional[str] = None  # Query param for page number (e.g., "page")
    max_pages: int = 10

    # Product page selectors
    name_selector: str = "h1"
    price_selector: str = "[class*='price']"
    compare_at_selector: Optional[str] = None
    availability_selector: Optional[str] = None
    sku_selector: Optional[str] = None
    category_selector: Optional[str] = None

    # JSON-LD extraction (preferred if available)
    use_json_ld: bool = True

    # Request settings
    requires_js: bool = False  # Use Playwright if True
    base_url: Optional[str] = None  # For resolving relative URLs

    # Additional headers
    extra_headers: dict = field(default_factory=dict)


# Pre-configured brand configs
BRAND_CONFIGS: dict[str, BrandConfig] = {
    "trek": BrandConfig(
        brand_name="trek",
        start_urls=[
            "https://www.trekbikes.com/us/en_US/bikes/c/B100/",
        ],
        base_url="https://www.trekbikes.com",
        product_link_selector="a[href*='/bikes/'][href*='/p/']",
        product_link_pattern=r"/bikes/.+/p/\d+",
        pagination_selector="a[aria-label='Next']",
        name_selector="h1",
        price_selector="[class*='price']",
        compare_at_selector="[class*='compare'], [class*='was']",
        availability_selector="[class*='availability'], [class*='stock']",
        sku_selector="[itemprop='sku'], [data-sku]",
        category_selector="nav[aria-label='breadcrumb'] a:nth-last-child(2)",
        use_json_ld=True,
        requires_js=True,  # Trek uses JS for dynamic content
    ),

    "radpower": BrandConfig(
        brand_name="radpower",
        start_urls=[
            "https://www.radpowerbikes.com/collections/electric-bikes",
        ],
        base_url="https://www.radpowerbikes.com",
        product_link_selector="a.product-card__link",
        product_link_pattern=r"/products/[^/?]+",
        pagination_selector="a[rel='next']",
        name_selector="h1.product__title",
        price_selector=".product__price .price-item--regular",
        compare_at_selector=".product__price .price-item--sale",
        availability_selector=".product__availability",
        use_json_ld=True,
        requires_js=False,
    ),

    "specialized": BrandConfig(
        brand_name="specialized",
        start_urls=[
            "https://www.specialized.com/us/en/shop/bikes/c/bikes",
        ],
        base_url="https://www.specialized.com",
        product_link_selector="a.product-tile__link",
        product_link_pattern=r"/shop/bikes/[^/]+/[^/]+/p/",
        pagination_selector=".pagination__next a",
        name_selector="h1.product-name",
        price_selector=".product-price__value",
        compare_at_selector=".product-price__compare",
        availability_selector=".product-availability",
        use_json_ld=True,
        requires_js=True,
    ),

    # Example/template config for adding new brands
    "example": BrandConfig(
        brand_name="example",
        start_urls=["https://example.com/collections/bikes"],
        base_url="https://example.com",
        product_link_selector="a.product-link",
        product_link_pattern=r"/products/[^/?]+",
        pagination_selector="a.next-page",
        name_selector="h1.product-title",
        price_selector=".product-price",
        compare_at_selector=".compare-price",
        availability_selector=".stock-status",
        use_json_ld=True,
        requires_js=False,
    ),
}


def get_brand_config(brand_name: str) -> BrandConfig:
    """Get configuration for a brand by name."""
    brand_lower = brand_name.lower()
    if brand_lower not in BRAND_CONFIGS:
        available = ", ".join(BRAND_CONFIGS.keys())
        raise ValueError(f"Unknown brand: {brand_name}. Available: {available}")
    return BRAND_CONFIGS[brand_lower]
