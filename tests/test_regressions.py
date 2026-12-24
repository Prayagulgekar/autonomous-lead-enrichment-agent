"""Regression tests for bugs found during the QA review."""
import asyncio

import pytest

from agents.discovery_agent import classify
from config.settings import Settings
from core.browser import BrowserManager, check_response
from core.errors import ScrapeError
from core.preprocessing import clean_html
from core.robots import RobotsRules


def test_product_pages_are_not_mistaken_for_people_pages():
    assert classify("https://a.com/api-platform/api-management")[0] != "leadership"
    assert classify("https://a.com/team-collaboration")[0] != "team"
    assert classify("https://a.com/company/leadership")[0] == "leadership"
    assert classify("https://a.com/our-team")[0] == "team"


def test_repeated_job_titles_are_kept():
    page = clean_html("<main><h3>Ann Lee</h3><p>Co-Founder</p><h3>Bo Ray</h3>"
                      "<p>Co-Founder</p></main>", "https://a.com")
    assert page.text.count("Co-Founder") == 2


def test_encoded_and_structured_data_contacts():
    page = clean_html('<a href="mailto:%20sales@a.com">x</a><script type="application/ld+json">'
                      '{"@type":"Organization","email":"info@a.com"}</script>', "https://a.com")
    assert page.emails == ["sales@a.com", "info@a.com"]


def test_ordinary_title_is_not_a_challenge():
    check_response("https://a.com", 200, "Security Checks for your APIs")
    with pytest.raises(ScrapeError):
        check_response("https://a.com", 200, "Access Denied")


def test_robots_wildcards_and_precedence():
    rules = RobotsRules("User-agent: *\nDisallow: /*/private\nDisallow: /a\nAllow: /a/ok\n"
                        "Disallow: /*.pdf$\nCrawl-delay: 2", "LeadEnrichmentBot")
    assert not rules.can_fetch("https://a.com/en/private")
    assert not rules.can_fetch("https://a.com/a/no") and rules.can_fetch("https://a.com/a/ok")
    assert not rules.can_fetch("https://a.com/x.pdf") and rules.delay == 2
    named = RobotsRules("User-agent: *\nDisallow: /\n\nUser-agent: LeadEnrichmentBot\nDisallow:",
                        "LeadEnrichmentBot")
    assert named.can_fetch("https://a.com/x")


def test_browser_is_relaunched_after_a_crash():
    async def run():
        async with BrowserManager(Settings()) as manager:
            async with manager.session() as session:
                try:
                    await session._get_context()
                except ScrapeError as exc:
                    return str(exc)
                await manager._browser.close()  # simulate a crash
                context = await session._get_context()
                assert context.browser.is_connected()
    problem = asyncio.run(run())
    if problem:
        pytest.skip(problem)
