"""Token and cost accounting based only on usage reported by the provider."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class UsageRecord:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    missing_usage: bool = False

    def add(self, input_tokens: int | None, output_tokens: int | None) -> None:
        self.calls += 1
        if input_tokens is None or output_tokens is None:
            self.missing_usage = True
            return
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens


def estimate_cost(record: UsageRecord, input_price: float | None,
                  output_price: float | None) -> float | None:
    """USD estimate, or None when usage or prices are unknown."""
    if record.missing_usage or input_price is None or output_price is None:
        return None
    return round((record.input_tokens * input_price + record.output_tokens * output_price) / 1e6, 6)


def usage_summary(record: UsageRecord, provider: str, model: str,
                  input_price: float | None, output_price: float | None) -> dict:
    """Serializable usage report for one domain."""
    known = record.calls > 0 and not record.missing_usage
    cost = estimate_cost(record, input_price, output_price) if known else None
    note = None
    if not record.calls:
        note = "No successful LLM response; usage unavailable"
    elif record.missing_usage:
        note = "Provider did not report token usage"
    elif cost is None:
        note = "Cost unavailable: set LLM_INPUT_PRICE_PER_M and LLM_OUTPUT_PRICE_PER_M"
    return {
        "provider": provider, "model": model, "calls": record.calls,
        "input_tokens": record.input_tokens if known else None,
        "output_tokens": record.output_tokens if known else None,
        "total_tokens": record.input_tokens + record.output_tokens if known else None,
        "estimated_cost_usd": cost, "note": note,
    }
