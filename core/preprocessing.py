"""Turn raw HTML into compact, evidence-preserving text."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import unquote

from bs4 import BeautifulSoup, Comment

from utils.helpers import dedupe
from utils.quality import phone_in_context, valid_phone
from utils.validators import normalize_url

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\w+])\+\d{1,3}(?:[\s.\-()]{0,2}\d){7,12}(?!\d)")
_LINKEDIN_RE = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/in/[^/?#\s\"']+", re.I)
_NOISE_ATTR = re.compile(r"cookie|consent|gdpr|advert|newsletter-popup", re.I)
_DROP = ["script", "style", "svg", "noscript", "iframe", "canvas", "template", "form", "nav",
         "aside", "select"]
_BLOCKS = ["p", "div", "section", "article", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5",
           "h6", "ul", "ol", "table", "main", "header", "footer", "blockquote", "figure"]


@dataclass
class CleanPage:
    """Processed content of a single page."""

    url: str
    title: str = ""
    text: str = ""
    links: list[tuple[str, str]] = field(default_factory=list)  # (url, anchor text)
    emails: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    linkedin_urls: list[str] = field(default_factory=list)
    next_url: str | None = None


def _json_ld_facts(soup: BeautifulSoup) -> list[str]:
    """Read organisation and person facts that sites publish as JSON-LD."""
    wanted = ("name", "description", "email", "telephone", "jobTitle", "sameAs")
    facts: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            kind = str(node.get("@type", ""))
            if any(word in kind for word in ("Organization", "Corporation", "Person", "ContactPoint")):
                values = [f"{k}={node[k]}" for k in wanted if node.get(k)]
                if values:
                    facts.append(f"{kind}: " + "; ".join(values))
            for value in node.values():
                if isinstance(value, (dict, list)):
                    walk(value)

    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            walk(json.loads(tag.string or ""))
        except (json.JSONDecodeError, RecursionError):
            continue
    return facts


def clean_html(html: str, url: str, max_chars: int = 8_000) -> CleanPage:
    """Extract meaningful text, links and public contact details from HTML."""
    soup = BeautifulSoup(html or "", "html.parser")
    page = CleanPage(url=url, title=soup.title.get_text(strip=True) if soup.title else "")
    meta = soup.find("meta", attrs={"name": "description"})
    description = (meta.get("content") or "").strip() if meta else ""
    facts = _json_ld_facts(soup)

    # Links and contacts are read before navigation and footers are removed.
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        label = anchor.get_text(" ", strip=True) or anchor.get("aria-label", "")
        if href.lower().startswith("mailto:"):
            address = unquote(href[7:].split("?")[0]).strip()
            page.emails.append(address)
            anchor.append(f" [{address}]")
        elif href.lower().startswith("tel:"):
            page.phones.append(unquote(href[4:]))
        else:
            absolute = normalize_url(href, url)
            if not absolute:
                continue
            page.links.append((absolute, label))
            match = _LINKEDIN_RE.match(absolute)
            if match:
                page.linkedin_urls.append(match.group(0))
                anchor.append(f" [LinkedIn: {match.group(0)}]")
            rel = anchor.get("rel") or []
            if "next" in rel or label.lower() in ("next", "next page", "next →"):
                page.next_url = absolute

    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()
    for tag in soup(["pre", "code"]):  # Code samples hold example values, not contacts.
        tag.decompose()
    visible = " ".join(soup.get_text(" ").split())
    page.emails += EMAIL_RE.findall(" ".join(t for t in soup.stripped_strings))
    page.phones += [m.group() for m in PHONE_RE.finditer(visible)
                    if phone_in_context(visible, m.start())]

    for tag in soup(_DROP):
        # Some sites wrap the whole page in a form; keep anything holding the main heading.
        if not tag.decomposed and not (tag.name == "form" and tag.find("h1")):
            tag.decompose()
    for tag in soup.find_all(True):
        if tag.decomposed or tag.name in ("html", "body", "main"):
            continue
        marker = f"{tag.get('id', '')} {' '.join(tag.get('class', []))}"
        hidden = tag.has_attr("hidden") or tag.get("aria-hidden") == "true"
        chrome = tag.name in ("header", "footer") and not tag.find_parent(["main", "article"]) \
            and not tag.find("h1")
        if hidden or chrome or (_NOISE_ATTR.search(marker) and not tag.find(["h1", "main"])):
            tag.decompose()
    for heading in soup.find_all(["h1", "h2", "h3"]):
        heading.insert(0, "## ")
    for block in soup.find_all(_BLOCKS):
        block.insert_before("\n")
        block.append("\n")

    lines = [page.title, description, *facts, *soup.get_text(" ").splitlines()]
    page.text = "\n".join(_unique_lines(lines))[:max_chars]
    # Contacts published only in JSON-LD structured data.
    page.emails += EMAIL_RE.findall(" ".join(facts))
    page.phones += re.findall(r"telephone=([^;]+)", " ".join(facts))
    page.emails = dedupe([e.lower().strip(".") for e in page.emails if EMAIL_RE.fullmatch(e.strip("."))])
    page.phones = dedupe([p.strip() for p in page.phones if valid_phone(p)])
    page.linkedin_urls = dedupe(page.linkedin_urls)
    return page


def _unique_lines(lines: list[str]) -> list[str]:
    """Drop blanks, adjacent repeats and repeated long blocks.

    Short lines such as "Co-Founder" may legitimately appear once per person.
    """
    seen: set[str] = set()
    result: list[str] = []
    for raw in lines:
        line = " ".join(raw.split())
        low = line.lower()
        if not line or (result and result[-1].lower() == low) or (len(line) > 60 and low in seen):
            continue
        seen.add(low)
        result.append(line)
    return result


def build_chunks(pages: list[CleanPage], chunk_chars: int, max_total: int) -> list[str]:
    """Pack page texts (most important first) into chunks, removing repeated lines."""
    seen: set[str] = set()
    chunks: list[str] = []
    current, total = "", 0
    for page in pages:
        lines = [line for line in page.text.splitlines() if line.lower() not in seen]
        seen.update(line.lower() for line in lines if len(line) > 60)
        room = min(max_total - total, chunk_chars - 200)
        body = "\n".join(lines)[:max(room, 0)]
        if not body:
            continue
        block = f"=== SOURCE: {page.url} ===\n{body}\n\n"
        total += len(body)
        if current and len(current) + len(block) > chunk_chars:
            chunks.append(current)
            current = ""
        current += block
    if current:
        chunks.append(current)
    return chunks
