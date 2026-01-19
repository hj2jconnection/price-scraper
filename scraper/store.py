"""SQLite database storage for products and prices."""

import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = Path("./data/scraper.db")


def get_db_path() -> Path:
    """Get the database path, creating directory if needed."""
    db_path = DEFAULT_DB_PATH
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path


@contextmanager
def get_connection(db_path: Optional[Path] = None):
    """Get a database connection context manager."""
    path = db_path or get_db_path()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Optional[Path] = None):
    """Initialize the database with required tables."""
    with get_connection(db_path) as conn:
        cursor = conn.cursor()

        # Products table - stores product metadata
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS products (
                brand TEXT NOT NULL,
                product_id TEXT NOT NULL,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                category TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (brand, product_id)
            )
        """)

        # Product prices table - stores price snapshots
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS product_prices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                brand TEXT NOT NULL,
                product_id TEXT NOT NULL,
                scraped_at TEXT NOT NULL,
                currency TEXT DEFAULT 'USD',
                price REAL,
                compare_at_price REAL,
                in_stock INTEGER DEFAULT 1,
                raw_availability TEXT,
                raw_price_text TEXT,
                source TEXT DEFAULT 'html',
                extra_json TEXT,
                FOREIGN KEY (brand, product_id) REFERENCES products(brand, product_id)
            )
        """)

        # Index for efficient queries
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_prices_brand_product_date
            ON product_prices(brand, product_id, scraped_at DESC)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_prices_scraped_at
            ON product_prices(scraped_at DESC)
        """)

        logger.info(f"Database initialized at {db_path or get_db_path()}")


def upsert_product(product: dict, db_path: Optional[Path] = None):
    """Insert or update a product and its price snapshot."""
    now = datetime.utcnow().isoformat()

    with get_connection(db_path) as conn:
        cursor = conn.cursor()

        # Upsert product metadata
        cursor.execute("""
            INSERT INTO products (brand, product_id, name, url, category, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(brand, product_id) DO UPDATE SET
                name = excluded.name,
                url = excluded.url,
                category = excluded.category,
                updated_at = excluded.updated_at
        """, (
            product["brand"],
            product["product_id"],
            product["name"],
            product["url"],
            product.get("category"),
            now,
            now,
        ))

        # Insert price snapshot
        cursor.execute("""
            INSERT INTO product_prices (
                brand, product_id, scraped_at, currency, price,
                compare_at_price, in_stock, raw_availability,
                raw_price_text, source, extra_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            product["brand"],
            product["product_id"],
            now,
            product.get("currency", "USD"),
            product.get("price"),
            product.get("compare_at_price"),
            1 if product.get("in_stock", True) else 0,
            product.get("raw_availability"),
            product.get("raw_price_text"),
            product.get("source", "html"),
            product.get("extra_json"),
        ))

        logger.debug(f"Upserted product {product['product_id']}: {product['name']}")


def save_products(products: list[dict], db_path: Optional[Path] = None):
    """Save multiple products to the database."""
    for product in products:
        upsert_product(product, db_path)

    logger.info(f"Saved {len(products)} products to database")


def get_latest_prices(
    brand: str,
    limit: int = 100,
    db_path: Optional[Path] = None,
) -> list[dict]:
    """Get the most recent prices for a brand."""
    with get_connection(db_path) as conn:
        cursor = conn.cursor()

        # Get latest price per product
        cursor.execute("""
            SELECT
                p.brand,
                p.product_id,
                p.name,
                p.url,
                p.category,
                pp.scraped_at,
                pp.currency,
                pp.price,
                pp.compare_at_price,
                pp.in_stock,
                pp.raw_availability,
                pp.source
            FROM products p
            JOIN product_prices pp ON p.brand = pp.brand AND p.product_id = pp.product_id
            WHERE p.brand = ?
            AND pp.scraped_at = (
                SELECT MAX(scraped_at)
                FROM product_prices
                WHERE brand = p.brand AND product_id = p.product_id
            )
            ORDER BY pp.scraped_at DESC
            LIMIT ?
        """, (brand, limit))

        rows = cursor.fetchall()
        return [dict(row) for row in rows]


def get_all_brands(db_path: Optional[Path] = None) -> list[str]:
    """Get list of all brands in database."""
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT brand FROM products ORDER BY brand")
        return [row[0] for row in cursor.fetchall()]


def get_price_history(
    brand: str,
    product_id: str,
    limit: int = 30,
    db_path: Optional[Path] = None,
) -> list[dict]:
    """Get price history for a specific product."""
    with get_connection(db_path) as conn:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                scraped_at,
                currency,
                price,
                compare_at_price,
                in_stock,
                source
            FROM product_prices
            WHERE brand = ? AND product_id = ?
            ORDER BY scraped_at DESC
            LIMIT ?
        """, (brand, product_id, limit))

        rows = cursor.fetchall()
        return [dict(row) for row in rows]


def export_to_csv(
    brand: str,
    output_path: Path,
    latest_only: bool = True,
    db_path: Optional[Path] = None,
):
    """Export product data to CSV."""
    import csv

    if latest_only:
        rows = get_latest_prices(brand, limit=10000, db_path=db_path)
    else:
        # Get all price records
        with get_connection(db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT
                    p.brand,
                    p.product_id,
                    p.name,
                    p.url,
                    p.category,
                    pp.scraped_at,
                    pp.currency,
                    pp.price,
                    pp.compare_at_price,
                    pp.in_stock,
                    pp.raw_availability,
                    pp.source
                FROM products p
                JOIN product_prices pp ON p.brand = pp.brand AND p.product_id = pp.product_id
                WHERE p.brand = ?
                ORDER BY pp.scraped_at DESC
            """, (brand,))
            rows = [dict(row) for row in cursor.fetchall()]

    if not rows:
        logger.warning(f"No data to export for brand: {brand}")
        return

    # Write CSV
    fieldnames = list(rows[0].keys())

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    logger.info(f"Exported {len(rows)} rows to {output_path}")
