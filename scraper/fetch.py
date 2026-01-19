"""HTTP client with retries, throttling, and Playwright fallback."""

import asyncio
import logging
import random
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlparse

import httpx

from .config import BrandConfig

logger = logging.getLogger(__name__)

# Constants
DEFAULT_TIMEOUT = 30.0
MAX_RETRIES = 3
RETRY_STATUSES = {429, 500, 502, 503, 504}
MIN_DELAY = 1.0  # Minimum seconds between requests
MAX_DELAY = 2.0  # Maximum seconds between requests (adds jitter)

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

ARTIFACTS_DIR = Path("./artifacts/failures")


class FetchError(Exception):
    """Error during page fetch."""

    def __init__(self, url: str, message: str, status_code: Optional[int] = None):
        self.url = url
        self.status_code = status_code
        super().__init__(f"{message} (url={url}, status={status_code})")


class ThrottledClient:
    """HTTP client with rate limiting and retry logic."""

    def __init__(
        self,
        min_delay: float = MIN_DELAY,
        max_delay: float = MAX_DELAY,
        timeout: float = DEFAULT_TIMEOUT,
    ):
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.timeout = timeout
        self._last_request_time: float = 0
        self._client: Optional[httpx.AsyncClient] = None

    async def __aenter__(self):
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout),
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        )
        return self

    async def __aexit__(self, *args):
        if self._client:
            await self._client.aclose()

    async def _throttle(self):
        """Enforce rate limiting with jitter."""
        now = time.time()
        elapsed = now - self._last_request_time
        delay = random.uniform(self.min_delay, self.max_delay)

        if elapsed < delay:
            wait_time = delay - elapsed
            logger.debug(f"Throttling: waiting {wait_time:.2f}s")
            await asyncio.sleep(wait_time)

        self._last_request_time = time.time()

    async def fetch(
        self,
        url: str,
        extra_headers: Optional[dict] = None,
    ) -> str:
        """Fetch a URL with retries and throttling.

        Returns the HTML content as a string.
        Raises FetchError on failure after retries.
        """
        if not self._client:
            raise RuntimeError("Client not initialized. Use 'async with' context.")

        headers = {}
        if extra_headers:
            headers.update(extra_headers)

        last_error: Optional[Exception] = None

        for attempt in range(1, MAX_RETRIES + 1):
            await self._throttle()

            try:
                logger.info(f"Fetching {url} (attempt {attempt}/{MAX_RETRIES})")
                response = await self._client.get(url, headers=headers)

                if response.status_code == 200:
                    logger.debug(f"Successfully fetched {url}")
                    return response.text

                if response.status_code in RETRY_STATUSES:
                    logger.warning(
                        f"Retryable status {response.status_code} for {url}"
                    )
                    last_error = FetchError(url, "Retryable error", response.status_code)
                    # Exponential backoff for retries
                    await asyncio.sleep(2 ** attempt)
                    continue

                # Non-retryable error
                raise FetchError(
                    url,
                    f"HTTP error {response.status_code}",
                    response.status_code,
                )

            except httpx.TimeoutException as e:
                logger.warning(f"Timeout fetching {url}: {e}")
                last_error = FetchError(url, f"Timeout: {e}")
                await asyncio.sleep(2 ** attempt)

            except httpx.RequestError as e:
                logger.warning(f"Request error fetching {url}: {e}")
                last_error = FetchError(url, f"Request error: {e}")
                await asyncio.sleep(2 ** attempt)

        # All retries exhausted
        raise last_error or FetchError(url, "Unknown error after retries")


class PlaywrightFetcher:
    """Fetcher for JS-rendered pages using Playwright."""

    def __init__(
        self,
        min_delay: float = MIN_DELAY,
        max_delay: float = MAX_DELAY,
        timeout: float = DEFAULT_TIMEOUT * 1000,  # Playwright uses ms
    ):
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.timeout = timeout
        self._last_request_time: float = 0
        self._browser = None
        self._context = None
        self._playwright = None

    async def __aenter__(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise ImportError(
                "Playwright is required for JS-rendered sites. "
                "Install with: pip install playwright && playwright install chromium"
            )

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=True)
        self._context = await self._browser.new_context(
            user_agent=USER_AGENT,
        )
        return self

    async def __aexit__(self, *args):
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    async def _throttle(self):
        """Enforce rate limiting with jitter."""
        now = time.time()
        elapsed = now - self._last_request_time
        delay = random.uniform(self.min_delay, self.max_delay)

        if elapsed < delay:
            wait_time = delay - elapsed
            logger.debug(f"Throttling: waiting {wait_time:.2f}s")
            await asyncio.sleep(wait_time)

        self._last_request_time = time.time()

    async def fetch(self, url: str, extra_headers: Optional[dict] = None) -> str:
        """Fetch a JS-rendered page."""
        if not self._context:
            raise RuntimeError("Fetcher not initialized. Use 'async with' context.")

        await self._throttle()

        page = await self._context.new_page()

        if extra_headers:
            await page.set_extra_http_headers(extra_headers)

        try:
            logger.info(f"Fetching (Playwright) {url}")
            response = await page.goto(url, wait_until="networkidle", timeout=self.timeout)

            if response and response.status != 200:
                raise FetchError(url, f"HTTP error {response.status}", response.status)

            # Wait a bit for any late JS rendering
            await page.wait_for_timeout(1000)

            content = await page.content()
            logger.debug(f"Successfully fetched {url} via Playwright")
            return content

        except Exception as e:
            if isinstance(e, FetchError):
                raise
            raise FetchError(url, f"Playwright error: {e}")

        finally:
            await page.close()


def save_failure_artifact(url: str, html: str, error: str):
    """Save failed page HTML for debugging."""
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

    # Create safe filename from URL
    parsed = urlparse(url)
    safe_name = parsed.path.replace("/", "_").strip("_")[:50]
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    filename = f"{timestamp}_{safe_name}.html"

    filepath = ARTIFACTS_DIR / filename
    filepath.write_text(html, encoding="utf-8")

    # Also save error info
    error_file = ARTIFACTS_DIR / f"{timestamp}_{safe_name}_error.txt"
    error_file.write_text(f"URL: {url}\nError: {error}\n", encoding="utf-8")

    logger.info(f"Saved failure artifact to {filepath}")


async def fetch_pages(
    urls: list[str],
    config: BrandConfig,
) -> dict[str, str]:
    """Fetch multiple pages, returning a dict of url -> html content.

    Uses the appropriate fetcher based on config.requires_js.
    """
    results = {}

    fetcher_class = PlaywrightFetcher if config.requires_js else ThrottledClient

    async with fetcher_class() as fetcher:
        for url in urls:
            try:
                html = await fetcher.fetch(url, config.extra_headers)
                results[url] = html
            except FetchError as e:
                logger.error(f"Failed to fetch {url}: {e}")
                # Save empty result to indicate failure
                results[url] = ""

    return results
