"""Agent 2: decide which internal pages are worth visiting."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from utils.validators import same_site

# category: (score, pattern matched against the URL path and the link text)
CATEGORIES: dict[str, tuple[int, str]] = {
    "leadership": (100, r"leadership|founders|(executive|management)[- ]team"),
    "team": (95, r"^(our[- ])?team$|meet[- ](the|our)[- ]team|our[- ]people"),
    "about": (90, r"about([- ]us)?|who[- ]we[- ]are|our[- ]story"),
    "contact": (88, r"contact([- ](us|sales))?|get in touch|support"),
    "company": (80, r"company"),
    "product": (70, r"products?|platform|features"),
    "solutions": (65, r"solutions?|use[- ]cases?|industries"),
    "customers": (60, r"customers?|case[- ]stud(y|ies)|enterprise"),
    "pricing": (55, r"pricing|plans"),
}
_SKIP = re.compile(r"/(log-?in|sign-?(in|up)|register|auth|cart|checkout|legal|privacy|terms|"
                   r"cdn-cgi|changelog|tags?|search)(/|$)", re.I)
_FILES = re.compile(r"\.(pdf|png|jpe?g|gif|svg|webp|zip|gz|dmg|exe|mp4|mp3|xml|json|css|js)$", re.I)
_LOCALE = re.compile(r"^/(fr|de|es|pt|ja|jp|ko|zh|it|nl|ru)(-[a-z]{2})?(/|$)", re.I)
_LOW_VALUE = re.compile(r"/(blog|docs?|news|events|careers|jobs|community|guides|learn)(/|$)", re.I)
_PAGINATED = ("team", "leadership", "customers")


def classify(url: str, anchor: str = "") -> tuple[str | None, int]:
    """Return (category, score) for a link; (None, 0) means ignore it."""
    path = urlsplit(url).path.lower()
    if _SKIP.search(path) or _FILES.search(path) or _LOCALE.search(path):
        return None, 0
    segments = [s for s in path.split("/") if s]
    for name, (score, pattern) in CATEGORIES.items():
        word = re.compile(rf"\b({pattern})\b", re.I)
        in_path = bool(segments) and bool(word.search(segments[-1]))
        in_text = len(anchor) <= 40 and bool(word.search(anchor))
        if in_path or in_text:
            penalty = 50 if _LOW_VALUE.search(path) else 0
            penalty += 8 * max(len(segments) - 1, 0) + (0 if in_path else 5)
            return name, max(score - penalty, 1)
    return None, 0


class DiscoveryAgent:
    """A priority queue that grows as new links are found."""

    FALLBACK_PATHS = ("/about", "/company", "/contact", "/pricing", "/about-us", "/team")

    def __init__(self, domain: str) -> None:
        self.domain = domain
        self.queue: dict[str, tuple[str, int]] = {}  # url -> (category, score)
        self.visited_categories: dict[str, int] = {}

    def add_links(self, links: list[tuple[str, str]], allowed: set[str] | None = None) -> None:
        for url, anchor in links:
            if not any(same_site(url, d) for d in (allowed or {self.domain})):
                continue
            category, score = classify(url, anchor)
            if category and score > self.queue.get(url, ("", 0))[1]:
                self.queue[url] = (category, score)

    def add_fallbacks(self, root: str) -> None:
        """Try conventional paths, at low priority, only for categories no link covered."""
        found = {category for category, _ in self.queue.values()}
        for path in self.FALLBACK_PATHS:
            category, _ = classify(root.rstrip("/") + path)
            if category not in found:
                self.queue[root.rstrip("/") + path] = (category, 5)

    def add_pagination(self, next_url: str | None, category: str) -> None:
        if next_url and category in _PAGINATED and same_site(next_url, self.domain) \
                and self.visited_categories.get(category, 0) < 3:
            self.queue[next_url] = (category, CATEGORIES[category][0])

    def pop(self) -> tuple[str, str] | None:
        """Next URL, preferring categories that have not been covered yet."""
        if not self.queue:
            return None
        url = max(self.queue, key=lambda u: self.queue[u][1]
                  - 40 * self.visited_categories.get(self.queue[u][0], 0))
        category, _ = self.queue.pop(url)
        return url, category

    def mark_visited(self, category: str) -> None:
        self.visited_categories[category] = self.visited_categories.get(category, 0) + 1
