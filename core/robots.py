"""robots.txt rules with ``*`` and ``$`` wildcards (longest match wins, Allow wins ties)."""
from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit


class RobotsRules:
    def __init__(self, text: str = "", agent: str = "*", disallow_all: bool = False) -> None:
        self.disallow_all = disallow_all
        self.rules: list[tuple[bool, str]] = []
        self.delay = 0.0
        groups: list[tuple[list[str], list[tuple[str, str]]]] = []
        names: list[str] = []
        body: list[tuple[str, str]] = []
        for raw in text.splitlines():
            key, sep, value = raw.split("#", 1)[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if not sep:
                continue
            if key == "user-agent":
                if body:  # A User-agent line after rules starts a new group.
                    groups.append((names, body))
                    names, body = [], []
                names.append(value.lower())
            elif names and key in ("allow", "disallow", "crawl-delay"):
                body.append((key, value))
        groups.append((names, body))

        chosen = [b for n, b in groups if agent.lower() in n] or [b for n, b in groups if "*" in n]
        for group in chosen:
            for key, value in group:
                if key == "crawl-delay":
                    try:
                        self.delay = float(value)
                    except ValueError:
                        pass
                elif value:
                    self.rules.append((key == "allow", unquote(value)))

    def can_fetch(self, url: str) -> bool:
        if self.disallow_all:
            return False
        parts = urlsplit(url)
        path = unquote(parts.path or "/") + (f"?{unquote(parts.query)}" if parts.query else "")
        best = (0, True)
        for allow, pattern in self.rules:
            anchored = pattern.endswith("$")
            regex = ".*".join(re.escape(p) for p in pattern.removesuffix("$").split("*"))
            if re.match(regex + ("$" if anchored else ""), path):
                best = max(best, (len(pattern), allow))
        return best[1]
