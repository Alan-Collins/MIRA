"""Tests for the manager-settable LLM price set."""

from __future__ import annotations

import pytest

from mira.llm.pricing import (
    DEFAULT_PRICES,
    PRICE_CONFIG_KEYS,
    Prices,
    load_prices,
)


class FakeConfigRepo:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self._values = dict(values or {})

    async def get(self, key: str) -> str | None:
        return self._values.get(key)


def _prices(**overrides) -> Prices:
    base = dict(
        input=3.00, cache_write=3.75, cache_read=0.30, output=15.00,
        batch_input=1.50, batch_cache_write=1.875, batch_cache_read=0.15,
        batch_output=7.50,
    )
    base.update(overrides)
    return Prices(**base)


# --- spend_usd -------------------------------------------------------------


def test_standard_input_priced_per_million_tokens() -> None:
    assert _prices().spend_usd(input_tokens=1_000_000, output_tokens=0) == pytest.approx(3.00)


def test_standard_output_priced_per_million_tokens() -> None:
    assert _prices().spend_usd(input_tokens=0, output_tokens=1_000_000) == pytest.approx(15.00)


def test_cache_write_and_read_use_their_own_rates() -> None:
    spend = _prices().spend_usd(
        input_tokens=0, output_tokens=0,
        cache_creation_tokens=1_000_000, cache_read_tokens=1_000_000,
    )
    assert spend == pytest.approx(3.75 + 0.30)


def test_batch_tokens_use_the_batch_rates() -> None:
    spend = _prices().spend_usd(
        input_tokens=1_000_000, output_tokens=1_000_000,
        cache_creation_tokens=1_000_000, cache_read_tokens=1_000_000,
        batch=True,
    )
    assert spend == pytest.approx(1.50 + 7.50 + 1.875 + 0.15)


def test_prices_apply_to_every_model() -> None:
    """One price set governs all models — there is no per-model table any more."""
    prices = _prices()
    mixed = prices.spend_usd(input_tokens=10_000, output_tokens=5_000)
    assert mixed == pytest.approx(10_000 * 3.00 / 1e6 + 5_000 * 15.00 / 1e6)


def test_zero_tokens_cost_nothing() -> None:
    assert _prices().spend_usd(input_tokens=0, output_tokens=0) == 0.0


# --- cache weights ---------------------------------------------------------


def test_cache_weights_are_price_ratios() -> None:
    """"Effective input tokens" is the price ratio, not a separate setting."""
    read_w, write_w = _prices().cache_weights()
    assert read_w == pytest.approx(0.30 / 3.00)
    assert write_w == pytest.approx(3.75 / 3.00)


def test_cache_weights_are_zero_when_input_is_free() -> None:
    read_w, write_w = _prices(input=0.0).cache_weights()
    assert (read_w, write_w) == (0.0, 0.0)


# --- load_prices -----------------------------------------------------------


async def test_load_prices_returns_defaults_when_unset() -> None:
    assert await load_prices(FakeConfigRepo()) == DEFAULT_PRICES


async def test_load_prices_reads_every_configured_field() -> None:
    values = {key: str(i + 1) for i, key in enumerate(PRICE_CONFIG_KEYS.values())}
    prices = await load_prices(FakeConfigRepo(values))
    for field_name, key in PRICE_CONFIG_KEYS.items():
        assert getattr(prices, field_name) == pytest.approx(float(values[key]))


async def test_load_prices_falls_back_per_field_on_bad_values() -> None:
    prices = await load_prices(
        FakeConfigRepo({"llm_price_input": "not-a-number", "llm_price_output": "20"})
    )
    assert prices.input == DEFAULT_PRICES.input
    assert prices.output == pytest.approx(20.0)


async def test_load_prices_rejects_negative_values() -> None:
    """A negative rate would credit usage back; fall back to the default."""
    prices = await load_prices(FakeConfigRepo({"llm_price_input": "-1"}))
    assert prices.input == DEFAULT_PRICES.input


async def test_load_prices_accepts_zero() -> None:
    """Zero is a legitimate rate (e.g. a provider that doesn't bill cache writes)."""
    prices = await load_prices(FakeConfigRepo({"llm_price_cache_write": "0"}))
    assert prices.cache_write == 0.0


async def test_load_prices_without_a_config_repo() -> None:
    assert await load_prices(None) == DEFAULT_PRICES
