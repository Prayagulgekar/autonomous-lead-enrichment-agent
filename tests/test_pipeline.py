"""End-to-end pipeline with a fake website and a fake LLM."""
import asyncio
import json

from config.settings import Settings
from core.browser import FetchedPage
from core.errors import ScrapeError
from core.llm_client import LLMResponse
from core.pipeline import Pipeline

HOME = ("<title>Acme</title><main><h1>Acme</h1><p>" + "Acme builds rocket software for space teams. " * 4
        + "</p><a href='mailto:sales@a.com'>Sales</a></main>")


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def fetch(self, url):
        if url == "https://a.com/":
            return FetchedPage(url, 200, HOME)
        raise ScrapeError("HTTP 404", "not_found")


class FakeBrowser:
    def session(self):
        return FakeSession()


class FakeLLM:
    name, model = "fake", "fake-model"

    async def complete(self, system, user):
        reply = {"company_name": "Acme", "company_overview": "Rocket software.",
                 "overview_sources": ["https://a.com/", "https://made-up.example/"]}
        return LLMResponse(json.dumps(reply), 100, 20)


def test_full_pipeline():
    pipeline = Pipeline(Settings(request_delay=0), FakeBrowser(), FakeLLM())
    result = asyncio.run(pipeline.process("a.com"))
    assert result.scraping_status == "success"
    assert result.contact_points.sales_emails == ["sales@a.com"]
    assert result.field_sources["company_overview"] == ["https://a.com/"]
    assert result.usage.total_tokens == 120 and result.usage.estimated_cost_usd is None
    assert 0 < result.data_confidence_score < 0.6
