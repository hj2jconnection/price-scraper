# Price Intelligence Scraper

MVP price intelligence scraper for bike brand DTC websites. Collects product catalog, pricing, and availability data.

## Features

- Daily scraping of bike brand websites
- Extracts: product name, SKU, price, compare-at price, availability, URL
- JSON-LD schema.org extraction (preferred) with HTML fallback
- SQLite database for persistence
- CSV export functionality
- Rate limiting with jitter (1-2 req/sec)
- Retry logic with exponential backoff
- Playwright support for JS-rendered sites
- Failure artifact saving for debugging

## Supported Brands

| Brand | Website | JS Required |
|-------|---------|-------------|
| Trek | trekbikes.com | Yes |
| Rad Power | radpowerbikes.com | No |
| Specialized | specialized.com | Yes |

## Installation

### Prerequisites

- Python 3.11+
- macOS (tested on)

### Setup

```bash
# Navigate to project directory
cd price-scraper

# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# For JS-rendered sites (Trek, Specialized), install Playwright browsers
playwright install chromium
```

## Usage

### Initialize Database

```bash
python -m scraper.cli init
```

### Run Scraper

```bash
# Scrape Trek bikes (default: 5 listing pages, 100 products max)
python -m scraper.cli run trek

# Scrape with custom limits
python -m scraper.cli run trek --max-pages 10 --max-products 200

# Enable debug logging
python -m scraper.cli run trek --log-level DEBUG

# Dry run (don't save to database)
python -m scraper.cli run trek --no-save
```

### View Latest Prices

```bash
# Show latest 20 products
python -m scraper.cli latest trek

# Show more products
python -m scraper.cli latest trek --limit 50
```

### Export to CSV

```bash
# Export latest prices to CSV
python -m scraper.cli export trek --out trek_prices.csv

# Export all historical data
python -m scraper.cli export trek --out trek_history.csv --all
```

### List Available Brands

```bash
python -m scraper.cli brands
```

## Project Structure

```
price-scraper/
├── scraper/
│   ├── __init__.py
│   ├── config.py      # Brand configurations (URLs, selectors)
│   ├── fetch.py       # HTTP client with retries, Playwright fallback
│   ├── parse.py       # HTML/JSON-LD extraction
│   ├── normalize.py   # Data cleaning and standardization
│   ├── store.py       # SQLite database operations
│   ├── cli.py         # Typer CLI commands
│   └── utils.py       # Helper functions
├── tests/
│   ├── fixtures/      # HTML fixtures for testing
│   ├── test_parse.py
│   └── test_normalize.py
├── data/              # SQLite database (created on first run)
├── artifacts/         # Failed page snapshots for debugging
├── requirements.txt
└── README.md
```

## Database Schema

### products

| Column | Type | Description |
|--------|------|-------------|
| brand | TEXT | Brand identifier |
| product_id | TEXT | Unique product ID (SKU or URL hash) |
| name | TEXT | Product name |
| url | TEXT | Product page URL |
| category | TEXT | Product category (nullable) |

### product_prices

| Column | Type | Description |
|--------|------|-------------|
| brand | TEXT | Brand identifier |
| product_id | TEXT | Product ID |
| scraped_at | TEXT | ISO timestamp |
| currency | TEXT | Currency code (USD, etc.) |
| price | REAL | Current price |
| compare_at_price | REAL | MSRP/compare-at price (nullable) |
| in_stock | INTEGER | 1 = in stock, 0 = out |
| raw_availability | TEXT | Original availability text |
| raw_price_text | TEXT | Original price text |
| source | TEXT | "json" or "html" |
| extra_json | TEXT | Full JSON-LD data (nullable) |

## Adding a New Brand

1. Edit `scraper/config.py`
2. Add a new `BrandConfig` entry:

```python
BRAND_CONFIGS["newbrand"] = BrandConfig(
    brand_name="newbrand",
    start_urls=["https://newbrand.com/collections/bikes"],
    base_url="https://newbrand.com",

    # Product discovery
    product_link_selector="a.product-link",
    product_link_pattern=r"/products/[^/?]+",

    # Pagination
    pagination_selector="a.next-page",

    # Product page selectors
    name_selector="h1.product-title",
    price_selector=".product-price",
    compare_at_selector=".compare-price",  # Optional
    availability_selector=".stock-status",  # Optional
    sku_selector="[data-sku]",              # Optional
    category_selector=".breadcrumb a:last-child",  # Optional

    # Options
    use_json_ld=True,   # Try JSON-LD first
    requires_js=False,  # Set True for JS-rendered sites
)
```

3. Test the new config:

```bash
python -m scraper.cli run newbrand --max-pages 1 --max-products 5 --log-level DEBUG
```

## Running Tests

```bash
# Run all tests
pytest

# Run with verbose output
pytest -v

# Run specific test file
pytest tests/test_normalize.py
```

## Politeness & Ethics

This scraper is designed to be respectful:

- **Rate limiting**: Max 1 request per second with random jitter
- **Retries**: Only on transient errors (429, 5xx, timeouts)
- **No bypass**: Does not circumvent paywalls, logins, or anti-bot measures
- **robots.txt**: Respect site policies (manual check recommended)
- **Conservative defaults**: Limited pages/products per run

## Troubleshooting

### Playwright issues

If you get Playwright errors:

```bash
# Reinstall browsers
playwright install chromium

# Or install all browsers
playwright install
```

### Rate limiting / 429 errors

The scraper has built-in backoff, but if issues persist, increase delays in `fetch.py`:

```python
MIN_DELAY = 2.0  # Increase from 1.0
MAX_DELAY = 4.0  # Increase from 2.0
```

### Failed parses

Check `./artifacts/failures/` for saved HTML snapshots. Update selectors in `config.py` as needed.

## License

Private use only. Respect website terms of service.
