"""LLM failures, retries and pipeline isolation, all mocked."""
import asyncio
import json

import httpx
import pytest

from agents.extraction_agent import ExtractionAgent, parse_response
from config.settings import Settings
from core.cost_tracker import UsageRecord, usage_summary
from core.errors import LLMError
from core.llm_client import LLMResponse, OpenAICompatibleProvider
from core.pipeline import Pipeline
from utils.helpers import retry_async


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    async def instant(_):
        return None
    monkeypatch.setattr(retry_async, "__defaults__", (3, 1.0, instant))


@pytest.mark.parametrize("text", ["not json", "[]", "{}", '{"industries": 5}'])
def test_invalid_llm_responses(text):
    with pytest.raises(LLMError):
        parse_response(text)


def test_bad_json_is_asked_again_and_usage_counted():
    class Fake:
        replies = ["oops", json.dumps({"company_name": "Acme"})]

        async def complete(self, system, user):
            return LLMResponse(self.replies.pop(0), 10, 5)

    usage = UsageRecord()
    data, errors = asyncio.run(ExtractionAgent(Fake()).run("a.com", ["text"], usage))
    assert data.company_name == "Acme" and errors == [] and usage.input_tokens == 20


def _provider(handler):
    return OpenAICompatibleProvider(
        Settings(llm_provider="openai", llm_api_key="test"),
        httpx.MockTransport(handler)
    )


def test_rate_limit_is_retried():
    seen = []

    def handler(request):
        seen.append(1)
        if len(seen) == 1:
            return httpx.Response(429, json={"error": {"message": "slow down"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    response = asyncio.run(_provider(handler).complete("s", "u"))
    assert len(seen) == 2 and response.input_tokens is None


def test_bad_key_is_not_retried():
    seen = []

    def handler(request):
        seen.append(1)
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    with pytest.raises(LLMError):
        asyncio.run(_provider(handler).complete("s", "u"))
    assert len(seen) == 1


def test_missing_usage_is_reported_as_unavailable():
    record = UsageRecord()
    record.add(None, None)
    summary = usage_summary(record, "openai", "m", 1.0, 1.0)
    assert summary["total_tokens"] is None and summary["estimated_cost_usd"] is None


def test_one_broken_company_does_not_stop_the_others():
    class BrokenBrowser:
        def session(self):
            raise RuntimeError("browser crashed")

    results = asyncio.run(Pipeline(Settings(), BrokenBrowser(), None).run(["a.com", "b.com"]))
    assert [r.scraping_status for r in results] == ["failed", "failed"]
    assert "browser crashed" in results[0].errors[0]


def test_other_providers_key_is_not_sent_to_openai():
    with pytest.raises(LLMError):
        OpenAICompatibleProvider(Settings(llm_provider="gemini", llm_api_key="test"))
