"""Typed application errors."""


class AgentError(Exception):
    """An expected failure that can be reported without crashing the run."""

    def __init__(self, message: str, kind: str = "error", retryable: bool = False,
                 retry_after: float | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.retryable = retryable
        self.retry_after = retry_after


class ScrapeError(AgentError):
    """A page or website could not be retrieved."""


class LLMError(AgentError):
    """The LLM call failed or returned unusable data."""
