"""LLM provider abstraction. Add a provider by subclassing LLMProvider."""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx

from config.settings import OPENAI_URL, Settings
from core.errors import LLMError
from utils.helpers import retry_async

log = logging.getLogger(__name__)


@dataclass
class LLMResponse:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    async def complete(self, system: str, user: str) -> LLMResponse:
        """Return the model's reply to a system and user prompt."""


class OpenAICompatibleProvider(LLMProvider):
    """Works with OpenAI and any service exposing /chat/completions."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        if not settings.llm_api_key:
            raise LLMError("LLM_API_KEY is not set (add it to .env or use --no-llm)", "config")
        if settings.llm_provider != "openai" and settings.llm_base_url == OPENAI_URL:
            # Never send another provider's key to OpenAI by accident.
            raise LLMError(f"Set LLM_BASE_URL and LLM_MODEL for {settings.llm_provider}", "config")
        self.settings = settings
        self.name = settings.llm_provider
        self.model = settings.llm_model
        self._transport = transport

    async def complete(self, system: str, user: str) -> LLMResponse:
        return await retry_async(lambda: self._request(system, user), self.settings.max_retries, 2.0)

    async def _request(self, system: str, user: str) -> LLMResponse:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"},
        }
        try:
            async with httpx.AsyncClient(timeout=120, transport=self._transport) as client:
                response = await client.post(
                    f"{self.settings.llm_base_url}/chat/completions", json=payload,
                    headers={"Authorization": f"Bearer {self.settings.llm_api_key}"})
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM network error: {type(exc).__name__}", "network", True) from exc

        if response.status_code >= 400:
            raise self._http_error(response)
        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"] or ""
            usage = data.get("usage") or {}
            return LLMResponse(text, usage.get("prompt_tokens"), usage.get("completion_tokens"))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LLMError("Unexpected LLM API response shape", "bad_response", True) from exc

    @staticmethod
    def _http_error(response: httpx.Response) -> LLMError:
        status = response.status_code
        try:
            detail = str(response.json()["error"]["message"])[:300]
        except (ValueError, KeyError, TypeError):
            detail = response.text[:300]
        exhausted = "insufficient_quota" in response.text
        try:
            retry_after = float(response.headers.get("retry-after", ""))
        except ValueError:
            retry_after = None
        retryable = (status == 429 and not exhausted) or status >= 500
        return LLMError(f"LLM API HTTP {status}: {detail}",
                        "rate_limited" if status == 429 else "api_error", retryable, retry_after)


PROVIDERS: dict[str, type[OpenAICompatibleProvider]] = {
    name: OpenAICompatibleProvider for name in ("openai", "gemini", "groq", "openrouter")
}


def create_provider(settings: Settings) -> LLMProvider:
    """Instantiate the configured provider."""
    try:
        return PROVIDERS[settings.llm_provider](settings)
    except KeyError:
        raise LLMError(f"Unknown LLM_PROVIDER {settings.llm_provider!r}; "
                       f"choose from {', '.join(PROVIDERS)}", "config") from None
