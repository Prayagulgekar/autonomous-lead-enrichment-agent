"""Small shared helpers."""
from __future__ import annotations

import asyncio
import logging
import random
from typing import Awaitable, Callable, TypeVar

from core.errors import AgentError

T = TypeVar("T")
log = logging.getLogger(__name__)


async def retry_async(
    operation: Callable[[], Awaitable[T]],
    attempts: int = 3,
    base_delay: float = 1.0,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Run an async operation, retrying retryable AgentErrors with exponential backoff."""
    for attempt in range(1, attempts + 1):
        try:
            return await operation()
        except AgentError as exc:
            if not exc.retryable or attempt == attempts:
                raise
            delay = exc.retry_after or base_delay * 2 ** (attempt - 1) + random.uniform(0, 0.3)
            delay = min(delay, 60.0)
            log.warning("Attempt %d/%d failed (%s); retrying in %.1fs", attempt, attempts, exc, delay)
            await sleep(delay)
    raise AssertionError("unreachable")  # pragma: no cover


def dedupe(items: list[str]) -> list[str]:
    """Remove blanks and case-insensitive duplicates, keeping order."""
    seen: dict[str, str] = {}
    for item in items:
        text = " ".join(str(item).split())
        if text:
            seen.setdefault(text.lower(), text)
    return list(seen.values())
