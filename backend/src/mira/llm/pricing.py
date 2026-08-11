"""The deployment's LLM token prices, set by a manager.

Rates are USD per 1,000,000 tokens, and **one price set governs every model**.
There is deliberately no per-model table any more: prices move (a discount on
the model MIRA runs today re-prices every limit derived from it), and a table
compiled into the source can only be corrected by someone with deployment
access. The manager sets the eight numbers in System Configuration → "LLM
Provider & Model", and every spend estimate and spend limit reads them from
there.

Standard and batch rates are separate because the batch API bills at its own
(usually halved) rate; ``llm_usage`` records which side a row came from, so a
batched call is priced as batched.

The defaults below are Anthropic Sonnet's published rates — the model the
default provider/tier resolves to — so a deployment that never touches the form
prices roughly as it did before this was configurable.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..storage.config_repository import ConfigRepository


@dataclass(frozen=True)
class Prices:
    """USD per 1M tokens, standard and batch."""

    input: float
    cache_write: float
    cache_read: float
    output: float
    batch_input: float
    batch_cache_write: float
    batch_cache_read: float
    batch_output: float

    def spend_usd(
        self,
        *,
        input_tokens: int,
        output_tokens: int,
        cache_creation_tokens: int = 0,
        cache_read_tokens: int = 0,
        batch: bool = False,
    ) -> float:
        """USD for the given token counts, at the standard or batch rates."""
        if batch:
            rate_in, rate_write, rate_read, rate_out = (
                self.batch_input, self.batch_cache_write,
                self.batch_cache_read, self.batch_output,
            )
        else:
            rate_in, rate_write, rate_read, rate_out = (
                self.input, self.cache_write, self.cache_read, self.output,
            )
        return (
            input_tokens * rate_in
            + output_tokens * rate_out
            + cache_creation_tokens * rate_write
            + cache_read_tokens * rate_read
        ) / 1_000_000

    def cache_weights(self) -> tuple[float, float]:
        """(cache_read, cache_write) weights for "effective input tokens".

        An effective-input total restates cached tokens as their equivalent in
        uncached input tokens, which *is* the price ratio — so the manager
        reporting derives it from the prices rather than from separate weight
        settings that could drift away from what the tokens actually cost. Free
        input makes the ratio meaningless, so it degrades to zero weights.
        """
        if self.input <= 0:
            return (0.0, 0.0)
        return (self.cache_read / self.input, self.cache_write / self.input)


# Anthropic Sonnet's published per-MTok rates; batch is the standard 50% off.
DEFAULT_PRICES = Prices(
    input=3.00,
    cache_write=3.75,
    cache_read=0.30,
    output=15.00,
    batch_input=1.50,
    batch_cache_write=1.875,
    batch_cache_read=0.15,
    batch_output=7.50,
)

# Field name -> system-config key.
PRICE_CONFIG_KEYS: dict[str, str] = {
    field.name: f"llm_price_{field.name}" for field in fields(Prices)
}


def _parse_rate(raw: str | None, default: float) -> float:
    """A rate, or ``default`` when it is missing, unparseable, or negative.

    Zero is allowed (OpenAI, for one, does not bill cache writes); a negative
    rate is not, because it would credit usage back and let a student's spend
    fall as they worked.
    """
    if raw is None:
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    if value < 0:
        return default
    return value


async def load_prices(config_repo: "ConfigRepository | None") -> Prices:
    """Read the manager-set price list, falling back per field."""
    if config_repo is None:
        return DEFAULT_PRICES
    values: dict[str, float] = {}
    for field_name, key in PRICE_CONFIG_KEYS.items():
        values[field_name] = _parse_rate(
            await config_repo.get(key), getattr(DEFAULT_PRICES, field_name)
        )
    return Prices(**values)
