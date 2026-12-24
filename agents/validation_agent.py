"""Agent 6: reject unsupported claims and score confidence."""
from __future__ import annotations

import re

from core.preprocessing import CleanPage
from core.schemas import CompanyResult, Leader, LLMExtraction, TargetAudience
from utils.helpers import dedupe
from utils.quality import (LEADERSHIP_ORDER, MAX_PRODUCTS, dedupe_products, role_category, supports,
                           title_is_qualified, without_customers)
from utils.validators import url_key


def _has(phrase: str, text: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text))


def _title_beside_name(page_text: str, name: str, title: str, others: set[str]) -> bool:
    """True if the title is on the name's line or the two lines below it.

    The search stops at the next person's name, so a neighbour's title is not borrowed.
    """
    words = [w for w in re.findall(r"\w+", title) if len(w) > 1 and w not in ("of", "and", "the")]
    lines = [" ".join(line.lower().split()) for line in page_text.splitlines()]
    for index, line in enumerate(lines):
        if not _has(name, line):
            continue
        window = [line]
        for following in lines[index + 1: index + 3]:
            if any(_has(other, following) for other in others):
                break
            window.append(following)
        joined = " ".join(window)
        if words and all(_has(word, joined) for word in words) \
                and not title_is_qualified(joined, title):
            return True
    return False


def verify_leaders(extracted: LLMExtraction, pages: list[CleanPage],
                   categories: dict[str, str] | None = None) -> list[Leader]:
    """Keep people whose name and title appear together on the cited page."""
    by_url = {url_key(p.url): p for p in pages}
    company = extracted.company_name.strip().lower()
    names = {" ".join(p.name.lower().split()) for p in extracted.leadership_team if p.name.strip()}
    verified: list[Leader] = []
    for person in extracted.leadership_team:
        page = by_url.get(url_key(person.source_url)) if person.source_url else None
        name, title = " ".join(person.name.split()), " ".join(person.job_title.split())
        if not page or len(name) < 3 or not title:
            continue
        if (categories or {}).get(page.url) == "customers":
            continue  # People on customer stories usually work elsewhere.
        employer = re.search(r"(?:\bat\b|@)\s+(.+)", title.lower())
        if employer and (not company or company not in employer.group(1)):
            continue
        if not _title_beside_name(page.text, name.lower(), title.lower(), names - {name.lower()}):
            continue
        # A profile URL must be on that page and its slug must match the surname.
        linkedin = None
        tokens = [t for t in re.findall(r"[a-z]+", name.lower()) if len(t) >= 3]
        for url in page.linkedin_urls:
            slug = url.rstrip("/").rsplit("/", 1)[-1].lower()
            if url.rstrip("/").lower() == person.linkedin_url.rstrip("/").lower() \
                    and tokens and tokens[-1] in slug:
                linkedin = url
        role = role_category(title)
        if role is None:  # former staff, advisors, investors
            continue
        verified.append(Leader(name=name, job_title=title, role=role,
                               linkedin_url=linkedin, source_url=page.url,
                               linkedin_source="company_website" if linkedin else None))
    return sorted(verified, key=lambda p: LEADERSHIP_ORDER[p.role])


def confidence(result: CompanyResult, categories: dict[str, str], inconsistent: bool = False) -> float:
    """Deterministic score: unsupported facts earn half, missing ones nothing, with caps."""
    audience = result.target_audience
    supported = result.field_sources

    def weight(present: bool, keys: tuple[str, ...], value: float) -> float:
        if not present:
            return 0.0
        return value if all(supported.get(k) for k in keys) else value / 2

    contacts = result.contact_points
    has_email = any((contacts.general_emails, contacts.sales_emails,
                     contacts.support_emails, contacts.partnership_emails))
    leaders = sum(1.0 if p.role in ("Founder", "Executive") else 0.5 for p in result.leadership_team)
    score = (
        weight(bool(result.company_name and result.company_overview),
               ("company_name", "company_overview"), 0.20)
        + weight(bool(result.products_services), ("products_services",), 0.15)
        + weight(bool(audience.ideal_customer_profile or audience.industries or audience.use_cases),
                 ("target_audience",), 0.15)
        + (0.12 if has_email else 0) + (0.03 if contacts.phone_numbers else 0)
        + (0.05 if contacts.contact_page else 0)
        + min(leaders, 3) / 3 * 0.20
        + min(len(set(categories.values()) & {"about", "company", "team", "leadership", "contact"}), 2) * 0.05
    )
    # A failed LinkedIn search says nothing about the accuracy of the company data.
    if any(not e.startswith("Search enrichment") for e in result.errors):
        score *= 0.9
    if inconsistent:  # The LLM made claims that the pages did not support.
        score *= 0.9
    cap = 0.95  # Summaries are machine-written, so never claim certainty.
    if not (result.company_overview and supported.get("company_overview")):
        cap = 0.5
    elif not result.leadership_team:
        cap = 0.75
    if len({url for urls in supported.values() for url in urls}) < 2:
        cap = min(cap, 0.7)  # Everything rests on a single page.
    if result.scraping_status == "partial":
        cap = min(cap, 0.6)
    return round(min(score, cap), 2)


class ValidationAgent:
    def run(self, domain: str, extracted: LLMExtraction | None, pages: list[CleanPage],
            result: CompanyResult, categories: dict[str, str] | None = None) -> bool:
        """Copy grounded LLM facts into the result. True if any claim was rejected."""
        if extracted is None:
            return False
        real = {url_key(p.url): p.url for p in pages}

        def sources(urls: list[str]) -> list[str]:
            return dedupe([real[url_key(u)] for u in urls if url_key(u) in real])

        def pages_with(value: str, urls: list[str] | None = None, minimum: float = 1.0) -> list[str]:
            chosen = pages if urls is None else [p for p in pages if p.url in sources(urls)]
            return [p.url for p in chosen if supports(value, p.text, minimum)]

        name = extracted.company_name.strip()
        name_pages = pages_with(name)
        result.company_name = name if name_pages else None  # Must appear on the website.
        result.company_overview = extracted.company_overview.strip() or None
        result.what_it_does = extracted.what_it_does.strip() or None

        products = {item: pages_with(item)
                    for item in dedupe_products(extracted.products_services, name)}
        supported_products = [item for item, urls in products.items() if urls]
        result.products_services = supported_products[:MAX_PRODUCTS]

        customers = {c: pages_with(c) for c in dedupe(extracted.named_customers)}
        named = [c for c, urls in customers.items() if urls]
        industries = without_customers(dedupe(extracted.industries), list(customers))
        industry_keys = {i.lower() for i in industries}

        result.target_audience = TargetAudience(
            ideal_customer_profile=extracted.ideal_customer_profile.strip() or None,
            target_customers=without_customers(dedupe(extracted.target_customers), list(customers)),
            business_types=[b for b in without_customers(dedupe(extracted.business_types), list(customers))
                            if b.lower() not in industry_keys],
            industries=industries,
            use_cases=without_customers(dedupe(extracted.use_cases), list(customers)),
            named_customers=named)
        audience = result.target_audience
        audience_evidence = {
            key: dedupe([u for item in getattr(audience, key)
                         for u in pages_with(item, extracted.audience_sources or None)
                         or pages_with(item)])
            for key in ("target_customers", "business_types", "industries", "use_cases")}
        audience_evidence["ideal_customer_profile"] = pages_with(
            audience.ideal_customer_profile or "", extracted.audience_sources, 0.4)

        people = verify_leaders(extracted, pages, categories)
        result.leadership_team = [p for p in people if p.role != "Team Member"]
        result.team_members = [p for p in people if p.role == "Team Member"]

        # Summaries are paraphrased: a cited page must share a good part of their words.
        evidence = {
            "company_name": name_pages,
            "company_overview": pages_with(result.company_overview or "", extracted.overview_sources, 0.4),
            "what_it_does": pages_with(result.what_it_does or "", extracted.overview_sources, 0.4),
            "products_services": dedupe([u for p in result.products_services for u in products[p]]),
            "target_audience": dedupe([u for urls in audience_evidence.values() for u in urls]),
            **audience_evidence,
            "named_customers": dedupe([u for c in named for u in customers[c]]),
            "leadership_team": dedupe([p.source_url for p in result.leadership_team]),
            "contact_points": result.contact_points.sources,
            "contact_page": [result.contact_points.contact_page] if result.contact_points.contact_page else [],
        }
        result.field_sources = {key: urls for key, urls in evidence.items() if urls}

        cited = extracted.overview_sources + extracted.products_sources + extracted.audience_sources
        return (len(people) < len(extracted.leadership_team)
                or len(supported_products) < len(products)
                or any(url_key(u) not in real for u in cited))
