"""Per-MTok Anthropic pricing for cost estimation.

Rates are USD per 1,000,000 tokens. Models are matched by substring against the
model name reported by the API. Unknown model names fall back to Sonnet rates
(the more expensive tier) so cost estimates trend conservative rather than
optimistic.
"""

from __future__ import annotations


_SONNET_RATES: dict[str, float] = {
    "input": 3.00,
    "output": 15.00,
    "cache_creation": 3.75,
    "cache_read": 0.30,
}

_HAIKU_RATES: dict[str, float] = {
    "input": 1.00,
    "output": 5.00,
    "cache_creation": 1.25,
    "cache_read": 0.10,
}


def resolve_rates(model: str) -> dict[str, float]:
    """Return the per-MTok rate dict for a given model name."""
    name = (model or "").lower()
    if "haiku" in name:
        return _HAIKU_RATES
    return _SONNET_RATES


def estimated_spend_usd(
    *,
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_creation_tokens: int = 0,
    cache_read_tokens: int = 0,
) -> float:
    """Return USD spend for the given token counts on the given model."""
    rates = resolve_rates(model)
    return (
        input_tokens * rates["input"]
        + output_tokens * rates["output"]
        + cache_creation_tokens * rates["cache_creation"]
        + cache_read_tokens * rates["cache_read"]
    ) / 1_000_000
