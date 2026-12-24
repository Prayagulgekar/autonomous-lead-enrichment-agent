"""Application settings loaded from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

try:  # .env support is optional at import time so unit tests stay lightweight.
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

# USD per 1M tokens (input, output), checked December 2026. Verify before relying on it.
KNOWN_PRICES: dict[str, tuple[float, float]] = {}
OPENAI_URL = "https://api.openai.com/v1"


def _number(name: str, default: float | None) -> float | None:
    """Read a numeric environment variable, with a clear error if it is malformed."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc
    if value < 0:
        raise ValueError(f"{name} must not be negative")
    return value


@dataclass
class Settings:
    """Runtime configuration."""

    llm_provider: str = "gemini"
    llm_api_key: str = field(default="", repr=False)
    llm_model: str = "gemini-3.5-flash-lite"
    llm_base_url: str = OPENAI_URL
    input_price_per_m: float | None = None
    output_price_per_m: float | None = None
    tavily_api_key: str = field(default="", repr=False)
    max_linkedin_searches: int = 10
    max_pages: int = 8
    page_timeout_ms: int = 30_000
    request_delay: float = 1.5
    concurrency: int = 2
    max_retries: int = 3
    user_agent_token: str = "LeadEnrichmentBot"
    max_chars_per_page: int = 8_000
    chunk_chars: int = 16_000
    max_total_chars: int = 40_000
    headless: bool = True

    @classmethod
    def from_env(cls) -> "Settings":
        """Build settings from the process environment and an optional .env file."""
        if load_dotenv:
            load_dotenv()
        model = os.getenv("LLM_MODEL", "").strip() or "gemini-3.5-flash-lite"
        base_url = (
            os.getenv("LLM_BASE_URL", "").strip()
            or "https://generativelanguage.googleapis.com/v1beta/openai"
            ).rstrip("/")
        builtin = KNOWN_PRICES.get(model) if base_url == OPENAI_URL else None
        return cls(
            llm_provider=os.getenv("LLM_PROVIDER", "").strip().lower() or "gemini",
            llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
            llm_model=model,
            llm_base_url=base_url,
            input_price_per_m=_number("LLM_INPUT_PRICE_PER_M", builtin[0] if builtin else None),
            output_price_per_m=_number("LLM_OUTPUT_PRICE_PER_M", builtin[1] if builtin else None),
            tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
            max_linkedin_searches=max(0, int(_number("MAX_LINKEDIN_SEARCHES", 10))),
            max_pages=max(1, int(_number("MAX_PAGES", 8))),
            page_timeout_ms=max(1000, int(_number("PAGE_TIMEOUT_MS", 30_000))),
            request_delay=_number("REQUEST_DELAY_SECONDS", 1.5),
            concurrency=max(1, int(_number("CONCURRENCY", 2))),
            max_retries=max(1, int(_number("MAX_RETRIES", 3))),
        )
