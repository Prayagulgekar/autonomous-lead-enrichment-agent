"""Pure data-quality rules: phones, emails, job titles, evidence and profile matching."""
from __future__ import annotations

import re

# ---------------------------------------------------------------- phone numbers
_PHONE_CHARS = re.compile(r"^\+?[\d\s().\-]+$")
_PHONE_CONTEXT = re.compile(r"(phone|call|\btel\b|mobile|whatsapp|contact|sales|support|office|toll[- ]?free)[^\d]{0,30}$", re.I)  # no other number in between
_EXAMPLE_CONTEXT = re.compile(r"(e\.g\.|example|placeholder|format|\bdemo number|\bsample)", re.I)


def valid_phone(raw: str) -> bool:
    """False for malformed, sequential, repeated or reserved-for-fiction numbers."""
    text = raw.strip()
    if not _PHONE_CHARS.match(text):
        return False
    digits = re.sub(r"\D", "", text)
    if not 8 <= len(digits) <= 15 or len(set(digits)) < 3:
        return False
    if re.search(r"(\d)\1{6}", digits):
        return False
    for i in range(len(digits) - 6):
        run = digits[i:i + 7]
        if run in "01234567890123456789" or run in "98765432109876543210":
            return False
    return not re.fullmatch(r"1?\d{3}55501\d\d", digits)  # NANP 555-01XX is fictional


def phone_in_context(text: str, start: int) -> bool:
    """A number written as plain text needs a nearby contact word and no 'example' wording."""
    before = text[max(start - 60, 0):start]
    return bool(_PHONE_CONTEXT.search(before)) and not _EXAMPLE_CONTEXT.search(before)


# ---------------------------------------------------------------- emails
EMAIL_GROUPS = {
    "event_emails": r"events?|conference|summit|meetup|webinar|hackathon|launch-?week",
    "sales_emails": r"sales|demo|enterprise",
    "support_emails": r"support|help|helpdesk",
    "partnership_emails": r"partner|partners|partnership|partnerships|alliances|bizdev",
    "legal_emails": r"legal|dmca|compliance|copyright",
    "privacy_emails": r"privacy|dpo|gdpr|dataprotection",
    "security_emails": r"security|abuse|vulnerability|disclosure",
    "general_emails": r"info|hello|hi|contact|team|press|media|office|admin",
}


def classify_email(email: str) -> str | None:
    """Return the ContactPoints field for a role address; None for personal or unknown ones."""
    local = email.lower().partition("@")[0]
    # An event word anywhere (e.g. "support-events@") outranks the role prefix.
    if re.search(rf"(^|[._+-])({EMAIL_GROUPS['event_emails']})([._+-]|\d|$)", local):
        return "event_emails"
    for group, pattern in EMAIL_GROUPS.items():
        if re.match(rf"({pattern})([._+-]|$)", local):
            return group
    return None


# ---------------------------------------------------------------- job titles
LEADERSHIP_ORDER = {"Founder": 0, "Executive": 1, "Leadership": 2, "Team Member": 3}


def role_category(title: str) -> str | None:
    """Founder, Executive, Leadership or Team Member; None if not a current employee."""
    low = " ".join(title.lower().replace("’", "'").split())
    if re.search(r"\b(former|formerly|previous|advis[oe]r|investor|board (member|observer))\b|\bex[- ]", low):
        return None
    if re.search(r"\b(assistant|associate|intern|chief of staff|office of)\b|\bto the\b|founder'?s'? office", low):
        return "Team Member"
    if re.search(r"\b(co[- ]?)?founder\b", low):
        return "Founder"
    if re.search(r"\b(ceo|cto|cfo|coo|cmo|cpo|cro|ciso|cio)\b|\bchief\b[\w&/,\- ]{1,50}?\bofficer\b|"
                 r"(?<!vice )(?<!vice-)\bpresident\b|\bmanaging director\b", low):
        return "Executive"
    if re.search(r"\b(vp|svp|evp|vice[- ]president|head of|director of|general counsel)\b|"
                 r"\b(engineering|product|sales|marketing) director\b", low):
        return "Leadership"
    return "Team Member"


def title_is_qualified(window: str, title: str) -> bool:
    """True if the page's wording changes the meaning, e.g. 'former CEO' for a claimed 'CEO'."""
    qualifiers = r"(former|previous|ex|vice|assistant to(?: the)?|advis[oe]r to(?: the)?|office of the|chief of staff to(?: the)?)"
    for match in re.finditer(rf"\b{qualifiers}[\s-]+{re.escape(title)}(?!\w)", window):
        if not title.startswith(match.group(1)):
            return True
    return False


# ---------------------------------------------------------------- evidence
_STOPWORDS = {"the", "and", "for", "with", "that", "this", "from", "are", "their", "its", "who",
              "into", "company", "platform", "provides", "offers"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in _STOPWORDS}


def supports(value: str, page_text: str, minimum: float = 1.0) -> bool:
    """True if enough of the value's meaningful words occur on the page.

    This is a word-overlap check, not proof that the statement is true.
    """
    if not value.strip():
        return False
    wanted = _words(value)
    if not wanted:  # Very short names such as "X1" must appear as written.
        return bool(re.search(rf"(?<!\w){re.escape(value.strip().lower())}(?!\w)", page_text.lower()))
    return len(wanted & _words(page_text)) / len(wanted) >= minimum


# ---------------------------------------------------------------- LinkedIn
_PROFILE = re.compile(r"^https://([a-z]{2,3}\.)?linkedin\.com/in/[^/?#\s]+/?$", re.I)


def linkedin_match(results: list[dict], name: str, company: str, job_title: str = "",
                   require_title: bool = False) -> tuple[str, str] | None:
    """Return (url, evidence title) only for one unambiguous current person-company match.

    With ``require_title`` the result must also mention the verified job title.
    """
    person, firm = re.escape(name.lower()), re.escape(company.lower())
    found: dict[str, str] = {}
    for item in results:
        url = str(item.get("url", "")).split("?")[0]
        title = " ".join(str(item.get("title", "")).lower().split())
        content = " ".join(str(item.get("content", "")).lower().split())
        if not _PROFILE.match(url) or not re.match(rf"{person}(?!\w)", title):
            continue
        if re.search(rf"\b(former|formerly|previously|ex)\b[^.|]{{0,40}}{firm}(?!\w)", f"{title} . {content}"):
            continue
        in_title = re.search(rf"(?<!\w){firm}(?!\w)", title[len(name):])
        current_role = re.search(rf"\b(founder|ceo|cto|cfo|coo|chief \w+ officer|president|vp|head of \w+) "
                                 rf"(at|of|@) {firm}(?!\w)", content)
        if job_title and re.search(rf"(?<!\w){re.escape(job_title.lower())} (at|of|@) {firm}(?!\w)", content):
            current_role = True
        if require_title and not (job_title and supports(job_title, f"{title} {content}")):
            continue
        if in_title or current_role:
            found[url.rstrip("/").lower()] = str(item.get("title", ""))
    if len(found) != 1:
        return None
    url, evidence = next(iter(found.items()))
    return url, evidence


# ---------------------------------------------------------------- lists
MAX_PRODUCTS = 10


def _product_key(item: str, company: str) -> str:
    text = re.split(r":| [-–—] |\(", item.lower())[0]
    if company:
        text = re.sub(rf"^\s*{re.escape(company.lower())}(?:'s)?\s+", "", text)
    words = [w.removesuffix("s") if len(w) > 3 else w for w in re.findall(r"[a-z0-9]+", text)]
    while len(words) > 1 and words[-1] in ("tool", "feature", "service", "product"):
        words.pop()
    return "".join(words)


def dedupe_products(items: list[str], company: str = "") -> list[str]:
    """Merge spelling variants of one product. Distinct names are never merged."""
    unique: dict[str, str] = {}
    for item in items:
        text = " ".join(item.split())
        if text:
            unique.setdefault(_product_key(text, company), text)
    return list(unique.values())


def without_customers(values: list[str], customers: list[str]) -> list[str]:
    """Remove named companies from a list of generic audience categories."""
    names = [re.escape(c.lower()) for c in customers if c.strip()]
    if not names:
        return values
    pattern = re.compile(rf"^(?:.*\b(?:like|such as)\s+)?(?:{'|'.join(names)})\b\s*(?:,.*)?$")
    return [v for v in values if not pattern.match(v.lower().strip())]
