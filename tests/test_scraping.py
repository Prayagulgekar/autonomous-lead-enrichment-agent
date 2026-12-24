"""Discovery and crawling with a fake browser session (no network)."""
import asyncio

from agents.discovery_agent import DiscoveryAgent, classify
from agents.scraping_agent import ScrapingAgent
from config.settings import Settings
from core.browser import FetchedPage, check_response
from core.errors import ScrapeError
from utils.helpers import retry_async

import pytest

SETTINGS = Settings(max_retries=2, request_delay=0, max_pages=4)


class FakeSession:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    async def fetch(self, url):
        self.calls.append(url)
        value = self.pages.get(url.rstrip("/"), ScrapeError("HTTP 404", "not_found"))
        if isinstance(value, Exception):
            raise value
        return FetchedPage(url, 200, value)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    async def instant(_):
        return None
    monkeypatch.setattr(retry_async, "__defaults__", (3, 1.0, instant))


def test_link_ranking():
    assert classify("https://a.com/about-us")[0] == "about"
    assert classify("https://a.com/x1", "Our Team")[0] == "team"
    assert classify("https://a.com/privacy")[0] is None
    assert classify("https://a.com/blog/about")[1] < classify("https://a.com/about")[1]
    agent = DiscoveryAgent("a.com")
    agent.add_links([("https://other.com/about", "About"), ("https://a.com/pricing", "Pricing")])
    assert list(agent.queue) == ["https://a.com/pricing"]


def test_crawl_survives_missing_and_failing_pages():
    home = '<a href="/about">About</a><a href="/team">Team</a><p>Home text</p>'
    session = FakeSession({"https://a.com": home, "https://a.com/about": "<p>About us</p>",
                           "https://a.com/team": ScrapeError("HTTP 500", "server_error", True)})
    result = asyncio.run(ScrapingAgent(SETTINGS).run(session, "a.com"))
    assert [p.url for p in result.pages] == ["https://a.com/", "https://a.com/about"]
    assert any("500" in e for e in result.errors)
    assert session.calls.count("https://a.com/team") == 2  # retried


def test_homepage_timeout_is_reported_not_raised():
    error = ScrapeError("Navigation timeout", "timeout", True)
    session = FakeSession({"https://a.com": error, "https://www.a.com": error})
    result = asyncio.run(ScrapingAgent(SETTINGS).run(session, "a.com"))
    assert result.pages == [] and len(result.errors) == 2 and len(session.calls) == 4


def test_blocked_site_is_not_retried():
    session = FakeSession({"https://a.com": ScrapeError("challenge", "blocked")})
    asyncio.run(ScrapingAgent(SETTINGS).run(session, "a.com"))
    assert session.calls == ["https://a.com/"]


@pytest.mark.parametrize("status,title,kind,retryable", [
    (404, "x", "not_found", False), (403, "x", "forbidden", False),
    (500, "x", "server_error", True), (429, "x", "rate_limited", True),
    (200, "Just a moment...", "blocked", False)])
def test_http_status_handling(status, title, kind, retryable):
    with pytest.raises(ScrapeError) as info:
        check_response("https://a.com", status, title)
    assert (info.value.kind, info.value.retryable) == (kind, retryable)
