"""Orchestrates the agents for each company."""
from __future__ import annotations

import asyncio
import logging
from typing import Callable

from agents.enrichment_agent import SearchEnricher, collect_contacts
from agents.extraction_agent import ExtractionAgent
from agents.scraping_agent import ScrapingAgent
from agents.validation_agent import ValidationAgent, confidence
from config.settings import Settings
from core.cost_tracker import UsageRecord, usage_summary
from core.llm_client import LLMProvider
from core.preprocessing import build_chunks
from core.schemas import CompanyResult, Usage

log = logging.getLogger(__name__)


class Pipeline:
    def __init__(self, settings: Settings, browser, provider: LLMProvider | None) -> None:
        self.settings = settings
        self.browser = browser
        self.provider = provider

    async def process(self, domain: str) -> CompanyResult:
        """Process one company. Never raises for ordinary failures."""
        result = CompanyResult(domain=domain)
        usage = UsageRecord()
        try:
            await self._process(domain, result, usage)
        except Exception as exc:  # Last line of defence: isolate each company.
            log.exception("Unexpected failure for %s", domain)
            result.errors.append(f"Unexpected error: {type(exc).__name__}: {exc}")
            result.scraping_status = "partial" if result.pages_visited else "failed"
        if self.provider:
            result.usage = Usage(**usage_summary(
                usage, self.provider.name, self.provider.model,
                self.settings.input_price_per_m, self.settings.output_price_per_m))
        return result

    async def _process(self, domain: str, result: CompanyResult, usage: UsageRecord) -> None:
        async with self.browser.session() as session:
            scrape = await ScrapingAgent(self.settings).run(session, domain)
        result.errors += scrape.errors
        result.pages_visited = len(scrape.pages)
        result.sources = [p.url for p in scrape.pages]
        if not any(len(p.text) >= 100 for p in scrape.pages):
            result.errors.append("No meaningful website content retrieved")
            return
        result.scraping_status = "partial"
        result.contact_points = collect_contacts(domain, scrape.pages, scrape.categories)

        extracted, inconsistent = None, False
        if self.provider is None:
            result.errors.append("LLM extraction skipped (--no-llm)")
        else:
            priority = ("home", "about", "company", "leadership", "team", "product")
            ordered = sorted(scrape.pages, key=lambda p: priority.index(c) if (
                c := scrape.categories.get(p.url)) in priority else len(priority))
            chunks = build_chunks(ordered, self.settings.chunk_chars, self.settings.max_total_chars)
            extracted, errors = await ExtractionAgent(self.provider).run(domain, chunks, usage)
            result.errors += errors
            inconsistent = ValidationAgent().run(
                domain, extracted, scrape.pages, result, scrape.categories)

        people = result.leadership_team + result.team_members
        if self.settings.tavily_api_key and people and result.company_name:
            enricher = SearchEnricher(self.settings.tavily_api_key)
            result.errors += await enricher.run(
                people, result.company_name, self.settings.max_linkedin_searches)

        if extracted and result.company_overview:
            llm_failed = any(e.startswith("LLM chunk") for e in result.errors)
            result.scraping_status = "partial" if llm_failed else "success"
        result.data_confidence_score = confidence(result, scrape.categories, inconsistent)

    async def run(self, domains: list[str],
                  on_result: Callable[[CompanyResult], None] | None = None) -> list[CompanyResult]:
        """Process companies with bounded concurrency, preserving input order."""
        limit = asyncio.Semaphore(self.settings.concurrency)

        async def one(domain: str) -> CompanyResult:
            async with limit:
                result = await self.process(domain)
                if on_result:
                    on_result(result)
                return result

        return await asyncio.gather(*(one(d) for d in domains))
