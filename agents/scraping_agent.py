"""Agent 3: crawl one company website within strict limits."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from agents.discovery_agent import DiscoveryAgent
from config.settings import Settings
from core.errors import ScrapeError
from core.preprocessing import CleanPage, clean_html
from utils.helpers import retry_async
from utils.validators import same_site, url_key

log = logging.getLogger(__name__)


@dataclass
class ScrapeResult:
    pages: list[CleanPage] = field(default_factory=list)
    categories: dict[str, str] = field(default_factory=dict)  # url -> category
    errors: list[str] = field(default_factory=list)


class ScrapingAgent:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def run(self, session, domain: str, start_url: str | None = None) -> ScrapeResult:
        """Visit the homepage, then the most relevant internal pages."""
        result = ScrapeResult()
        home = None
        candidates = [start_url] if start_url else [f"https://{domain}/", f"https://www.{domain}/"]
        for candidate in candidates:
            try:
                home = await self._fetch(session, candidate)
                break
            except ScrapeError as exc:
                result.errors.append(str(exc))
                if exc.kind in ("robots", "blocked", "forbidden"):
                    break  # Never work around an access restriction.
        if home is None:
            return result
        result.errors.clear()

        first = clean_html(home.html, home.url, self.settings.max_chars_per_page)
        seen = {url_key(home.url), *(url_key(c) for c in candidates)}
        allowed = {domain}
        if not same_site(home.url, domain):  # e.g. the company moved to a new domain
            allowed.add(home.url.split("/")[2].removeprefix("www."))
        result.pages.append(first)
        result.categories[home.url] = "home"

        discovery = DiscoveryAgent(domain)
        discovery.add_links(first.links, allowed)
        discovery.add_fallbacks("/".join(home.url.split("/")[:3]))

        attempts = 0
        while len(result.pages) < self.settings.max_pages and attempts < self.settings.max_pages * 2:
            item = discovery.pop()
            if item is None:
                break
            url, category = item
            if url_key(url) in seen:
                continue
            seen.add(url_key(url))
            attempts += 1
            try:
                fetched = await self._fetch(session, url)
            except ScrapeError as exc:
                if exc.kind == "not_found":
                    log.info("Skipping missing page %s", url)
                else:
                    result.errors.append(str(exc))
                    log.warning("%s", exc)
                if exc.kind in ("blocked", "rate_limited"):
                    break
                continue
            final = url_key(fetched.url)
            if final != url_key(url):
                if final in seen:
                    continue
                seen.add(final)
            if not any(same_site(fetched.url, d) for d in allowed):
                continue
            page = clean_html(fetched.html, fetched.url, self.settings.max_chars_per_page)
            result.pages.append(page)
            result.categories[fetched.url] = category
            discovery.mark_visited(category)
            discovery.add_links(page.links, allowed)
            discovery.add_pagination(page.next_url, category)
        return result

    async def _fetch(self, session, url: str):
        log.info("Visiting %s", url)
        return await retry_async(lambda: session.fetch(url), self.settings.max_retries)
