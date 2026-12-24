"""Agent 5: gather contacts from pages and optionally find LinkedIn URLs."""
from __future__ import annotations

import logging
import re

import httpx

from core.preprocessing import CleanPage
from core.schemas import ContactPoints, Leader
from utils.helpers import dedupe
from utils.quality import EMAIL_GROUPS, LEADERSHIP_ORDER, classify_email, linkedin_match

log = logging.getLogger(__name__)

def collect_contacts(domain: str, pages: list[CleanPage], categories: dict[str, str]) -> ContactPoints:
    """Build contact data only from strings actually present on the website (no LLM)."""
    contacts = ContactPoints()
    groups: dict[str, list[str]] = {name: [] for name in EMAIL_GROUPS}
    phones: list[str] = []
    for page in pages:
        found: list[str] = []
        for email in page.emails:
            host = email.partition("@")[2]
            group = classify_email(email)  # Personal-looking addresses are left out.
            if group and (host == domain or host.endswith("." + domain)):
                groups[group].append(email)
                found.append(email)
        phones += page.phones
        found += page.phones
        for value in found:
            urls = contacts.value_sources.setdefault(value, [])
            if page.url not in urls:
                urls.append(page.url)
        if found:
            contacts.sources.append(page.url)
    for group, values in groups.items():
        setattr(contacts, group, dedupe(values))
    contacts.phone_numbers = dedupe(phones)
    contacts.contact_page = next((u for u, c in categories.items() if c == "contact"), None)
    return contacts


class SearchEnricher:
    """Find LinkedIn profiles with Tavily. Accepts only name AND company matches."""

    URL = "https://api.tavily.com/search"

    def __init__(self, api_key: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.api_key = api_key
        self._transport = transport

    async def run(self, leaders: list[Leader], company: str, limit: int = 5) -> list[str]:
        errors: list[str] = []
        missing = sorted((p for p in leaders if not p.linkedin_url),
                         key=lambda p: LEADERSHIP_ORDER[p.role])[:limit]
        async with httpx.AsyncClient(timeout=30, transport=self._transport) as client:
            for leader in missing:
                try:
                    response = await client.post(
                        self.URL, headers={"Authorization": f"Bearer {self.api_key}"},
                        json={"query": f"{leader.name} {leader.job_title} {company} LinkedIn", "max_results": 5,
                              "include_domains": ["linkedin.com"]})
                    response.raise_for_status()
                    match = linkedin_match(
                        response.json().get("results", []), leader.name, company,
                        leader.job_title, require_title=leader.role == "Team Member")
                except (httpx.HTTPError, ValueError, AttributeError) as exc:
                    errors.append(f"Search enrichment failed: {type(exc).__name__}")
                    log.warning(errors[-1])
                    break
                if match:
                    leader.linkedin_url, leader.linkedin_evidence = match
                    leader.linkedin_source = "search_api"
        return errors
