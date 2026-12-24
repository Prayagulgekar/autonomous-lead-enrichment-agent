"""Playwright wrapper: one shared browser, one isolated session per company."""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

from config.settings import Settings
from core.errors import ScrapeError
from core.robots import RobotsRules

log = logging.getLogger(__name__)

# Anchored so that ordinary titles such as "Security Checks for APIs" do not match.
_BLOCKED_TITLE = re.compile(r"^\s*(just a moment|attention required|access denied|are you a human|"
                            r"verify (that )?you are( a)? human|security check)\b", re.I)
_RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


@dataclass
class FetchedPage:
    """A rendered web page."""

    url: str
    status: int
    html: str


def check_response(url: str, status: int, title: str) -> None:
    """Raise ScrapeError for HTTP errors and anti-bot challenge pages."""
    if _BLOCKED_TITLE.match(title):
        raise ScrapeError(f"Anti-bot or access challenge at {url}; not bypassing", "blocked")
    if status >= 400:
        kind = {403: "forbidden", 401: "forbidden", 404: "not_found", 429: "rate_limited"}.get(
            status, "server_error" if status >= 500 else "http_error")
        raise ScrapeError(f"HTTP {status} for {url}", kind, retryable=status in _RETRY_STATUS)


class BrowserManager:
    """Owns the Chromium process and relaunches it if it crashes."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._playwright = None
        self._browser = None
        self._lock = asyncio.Lock()

    async def __aenter__(self) -> "BrowserManager":
        self._playwright = await async_playwright().start()
        return self

    async def __aexit__(self, *_: object) -> None:
        try:
            if self._browser:
                await self._browser.close()
        except PlaywrightError as exc:
            log.debug("Browser close failed: %s", exc)
        finally:
            await self._playwright.stop()

    async def _get_browser(self):
        async with self._lock:
            if self._browser is None or not self._browser.is_connected():
                try:
                    self._browser = await self._playwright.chromium.launch(
                        headless=self.settings.headless)
                except PlaywrightError as exc:
                    raise ScrapeError(
                        f"Could not start Chromium (run 'playwright install chromium'): {exc}",
                        "browser") from exc
            return self._browser

    def session(self) -> "BrowserSession":
        """Create an isolated browsing session."""
        return BrowserSession(self)


class BrowserSession:
    """A browser context with robots.txt checks and polite request pacing."""

    def __init__(self, manager: BrowserManager) -> None:
        self.manager = manager
        self.settings = manager.settings
        self._context = None
        self._robots: dict[str, RobotsRules] = {}
        self._last_request = 0.0

    async def __aenter__(self) -> "BrowserSession":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._reset()

    async def _reset(self) -> None:
        context, self._context = self._context, None
        if context:
            try:
                await context.close()
            except PlaywrightError as exc:
                log.debug("Context close failed: %s", exc)

    async def _get_context(self):
        if self._context is not None and not self._context.browser.is_connected():
            await self._reset()  # The browser crashed; start a fresh one.
        if self._context is None:
            browser = await self.manager._get_browser()
            try:
                probe = await browser.new_page()
                default_agent = await probe.evaluate("navigator.userAgent")
                await probe.close()
                # Identify ourselves honestly instead of hiding that this is a bot.
                self._context = await browser.new_context(
                    user_agent=f"{default_agent} {self.settings.user_agent_token}/1.0")
                await self._context.route("**/*", self._skip_heavy_assets)
            except PlaywrightError as exc:
                await self._reset()
                raise ScrapeError(f"Browser failed: {str(exc).splitlines()[0]}",
                                  "browser", retryable=True) from exc
        return self._context

    @staticmethod
    async def _skip_heavy_assets(route) -> None:
        if route.request.resource_type in {"image", "media", "font"}:
            await route.abort()
        else:
            await route.continue_()

    async def _robots_for(self, url: str) -> RobotsRules:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            context = await self._get_context()
            try:
                response = await context.request.get(
                    origin + "/robots.txt", timeout=self.settings.page_timeout_ms)
                status = response.status
                body = await response.text() if status < 400 else ""
            except PlaywrightError as exc:
                await self._reset()
                raise ScrapeError(f"Website unreachable ({origin}): {str(exc).splitlines()[0]}",
                                  "network", retryable=True) from exc
            if status >= 500 or status == 429:
                raise ScrapeError(f"robots.txt returned HTTP {status} for {origin}",
                                  "server_error", retryable=True)
            self._robots[origin] = RobotsRules(
                body, self.settings.user_agent_token, disallow_all=status in (401, 403))
        return self._robots[origin]

    async def fetch(self, url: str) -> FetchedPage:
        """Render one page, respecting robots.txt. Raises ScrapeError."""
        robots = await self._robots_for(url)
        agent = self.settings.user_agent_token
        if not robots.can_fetch(url):
            raise ScrapeError(f"Disallowed by robots.txt: {url}", "robots")
        delay = max(self.settings.request_delay, min(robots.delay, 10.0))
        loop = asyncio.get_running_loop()
        await asyncio.sleep(max(0.0, self._last_request + delay - loop.time()))
        self._last_request = loop.time()

        page = None
        try:
            context = await self._get_context()
            page = await context.new_page()
            response = await page.goto(url, wait_until="domcontentloaded",
                                       timeout=self.settings.page_timeout_ms)
            await self._settle(page)
            status = response.status if response else 200
            check_response(url, status, await page.title())
            if page.url != url:  # A redirect must also be allowed by robots.txt.
                if not (await self._robots_for(page.url)).can_fetch(page.url):
                    raise ScrapeError(f"Redirect disallowed by robots.txt: {page.url}", "robots")
            return FetchedPage(page.url, status, await page.content())
        except PlaywrightTimeout as exc:
            raise ScrapeError(f"Navigation timeout: {url}", "timeout", retryable=True) from exc
        except PlaywrightError as exc:
            await self._reset()  # Covers crashed pages and browsers.
            raise ScrapeError(f"Browser/network error for {url}: {str(exc).splitlines()[0]}",
                              "network", retryable=True) from exc
        finally:
            if page:
                try:
                    await page.close()
                except PlaywrightError:
                    pass

    @staticmethod
    async def _settle(page) -> None:
        """Give JavaScript-rendered and lazy-loaded content time to appear."""
        try:
            await page.wait_for_load_state("networkidle", timeout=8_000)
        except PlaywrightTimeout:
            pass  # Sites with analytics polling never go idle.
        await page.evaluate("window.scrollTo(0, document.body ? document.body.scrollHeight : 0)")
        await page.wait_for_timeout(700)
