"""Domain and URL validation and normalisation."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

_LABEL = r"(?!-)[a-z0-9-]{1,63}(?<!-)"
_DOMAIN_RE = re.compile(rf"^(?:{_LABEL}\.)+(?:[a-z]{{2,63}}|xn--[a-z0-9-]{{2,59}})$")
_TRACKING = ("utm_", "gclid", "fbclid", "ref", "hsa_")


def normalize_domain(raw: str) -> str:
    """Turn user input such as ``https://www.Postman.com/x`` into ``postman.com``.

    Raises:
        ValueError: if the input is not a public domain name.
    """
    text = (raw or "").strip().lower()
    if not text or any(c.isspace() for c in text):
        raise ValueError(f"Invalid domain: {raw!r}")
    if "://" not in text:
        text = "https://" + text
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or parts.username:
        raise ValueError(f"Invalid domain: {raw!r}")
    host = (parts.hostname or "").rstrip(".").removeprefix("www.")
    if len(host) > 253 or not _DOMAIN_RE.match(host):
        raise ValueError(f"Invalid domain: {raw!r}")
    return host


def prepare_domains(raw_domains: list[str]) -> tuple[list[str], list[tuple[str, str]]]:
    """Validate and de-duplicate domains. Returns (valid, [(input, error)])."""
    valid: dict[str, None] = {}
    invalid: list[tuple[str, str]] = []
    for raw in raw_domains:
        try:
            valid[normalize_domain(raw)] = None
        except ValueError as exc:
            invalid.append((str(raw), str(exc)))
    return list(valid), invalid


def normalize_url(url: str, base: str = "") -> str | None:
    """Return a canonical absolute http(s) URL, or None if unusable."""
    try:
        parts = urlsplit(urljoin(base, url.strip()))
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return None
        query = urlencode(
            [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith(_TRACKING)]
        )
        path = parts.path.rstrip("/") or "/"
        return urlunsplit((parts.scheme, parts.netloc.lower(), path, query, ""))
    except ValueError:
        return None


def same_site(url: str, domain: str) -> bool:
    """True if the URL's host is the domain or one of its subdomains."""
    host = (urlsplit(url).hostname or "").lower()
    return host == domain or host.endswith("." + domain)


def url_key(url: str) -> str:
    """Key for duplicate detection (ignores scheme and ``www.``)."""
    parts = urlsplit(url)
    host = parts.netloc.lower().removeprefix("www.")
    return f"{host}{parts.path.rstrip('/').lower()}?{parts.query}"
