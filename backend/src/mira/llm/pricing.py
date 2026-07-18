"""Per-MTok LLM pricing for cost estimation, spanning providers.

Rates are USD per 1,000,000 tokens. Models are matched by substring against the
model name reported by the API, so the table covers both Anthropic (haiku /
sonnet …) and OpenAI (gpt-5.x …) model families. Unknown model names fall back
to Sonnet rates (an expensive tier) so cost estimates trend conservative rather
than optimistic.

For OpenAI, ``cache_read`` uses OpenAI's cached-input discount and
``cache_creation`` equals the input rate — OpenAI caches shared prefixes
automatically and does not bill cache writes separately (MIRA never reports
cache-creation tokens for OpenAI, so this only guards stray inputs).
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


def _openai_rates(input_: float, output: float, cache_read: float) -> dict[str, float]:
    return {
        "input": input_,
        "output": output,
        # OpenAI doesn't bill cache writes; charge them at the input rate.
        "cache_creation": input_,
        "cache_read": cache_read,
    }


# OpenAI models, matched by substring. Ordered most-specific-first so that
# "gpt-5.4-mini"/"-nano" win over the bare "gpt-5.4" prefix. Rates verified from
# the OpenAI pricing page (July 2026).
_OPENAI_RATES: list[tuple[str, dict[str, float]]] = [
    ("gpt-5.6-sol", _openai_rates(5.00, 30.00, 0.50)),
    ("gpt-5.6-terra", _openai_rates(2.50, 15.00, 0.25)),
    ("gpt-5.6-luna", _openai_rates(1.00, 6.00, 0.10)),
    ("gpt-5.5", _openai_rates(5.00, 30.00, 0.50)),
    ("gpt-5.4-nano", _openai_rates(0.20, 1.25, 0.02)),
    ("gpt-5.4-mini", _openai_rates(0.75, 4.50, 0.075)),
    ("gpt-5.4", _openai_rates(2.50, 15.00, 0.25)),
]


def resolve_rates(model: str) -> dict[str, float]:
    """Return the per-MTok rate dict for a given model name."""
    name = (model or "").lower()
    for substring, rates in _OPENAI_RATES:
        if substring in name:
            return rates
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
