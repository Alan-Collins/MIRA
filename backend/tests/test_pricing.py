"""Tests for LLM pricing helpers."""

from __future__ import annotations

import pytest

from mira.llm.pricing import estimated_spend_usd, resolve_rates


def test_sonnet_rates() -> None:
    rates = resolve_rates("claude-sonnet-4-6")
    assert rates == {
        "input": 3.00,
        "output": 15.00,
        "cache_creation": 3.75,
        "cache_read": 0.30,
    }


def test_haiku_rates() -> None:
    rates = resolve_rates("claude-haiku-4-5-20251001")
    assert rates == {
        "input": 1.00,
        "output": 5.00,
        "cache_creation": 1.25,
        "cache_read": 0.10,
    }


def test_unknown_model_defaults_to_sonnet() -> None:
    """Unknown model names fall back to Sonnet rates (conservative default)."""
    assert resolve_rates("some-future-model") == resolve_rates("claude-sonnet-4-6")
    assert resolve_rates("") == resolve_rates("claude-sonnet-4-6")


def test_estimated_spend_usd_sonnet_pure_input() -> None:
    """1,000,000 input tokens on Sonnet = $3.00."""
    spend = estimated_spend_usd(
        model="claude-sonnet-4-6",
        input_tokens=1_000_000, output_tokens=0,
    )
    assert spend == pytest.approx(3.00)


def test_estimated_spend_usd_sonnet_pure_output() -> None:
    """1,000,000 output tokens on Sonnet = $15.00."""
    spend = estimated_spend_usd(
        model="claude-sonnet-4-6",
        input_tokens=0, output_tokens=1_000_000,
    )
    assert spend == pytest.approx(15.00)


def test_estimated_spend_usd_sonnet_cache() -> None:
    """1M cache_creation = $3.75; 1M cache_read = $0.30."""
    spend = estimated_spend_usd(
        model="claude-sonnet-4-6",
        input_tokens=0, output_tokens=0,
        cache_creation_tokens=1_000_000, cache_read_tokens=1_000_000,
    )
    assert spend == pytest.approx(3.75 + 0.30)


def test_estimated_spend_usd_haiku() -> None:
    """1M of each on Haiku = $1 + $5 + $1.25 + $0.10 = $7.35."""
    spend = estimated_spend_usd(
        model="claude-haiku-4-5-20251001",
        input_tokens=1_000_000, output_tokens=1_000_000,
        cache_creation_tokens=1_000_000, cache_read_tokens=1_000_000,
    )
    assert spend == pytest.approx(7.35)


def test_estimated_spend_usd_combined_sonnet() -> None:
    """Realistic chat-session token mix on Sonnet."""
    spend = estimated_spend_usd(
        model="claude-sonnet-4-6",
        input_tokens=10_000, output_tokens=5_000,
        cache_creation_tokens=20_000, cache_read_tokens=100_000,
    )
    expected = (
        10_000 * 3.00 / 1_000_000
        + 5_000 * 15.00 / 1_000_000
        + 20_000 * 3.75 / 1_000_000
        + 100_000 * 0.30 / 1_000_000
    )
    assert spend == pytest.approx(expected)


def test_estimated_spend_usd_zero_tokens() -> None:
    spend = estimated_spend_usd(model="claude-sonnet-4-6", input_tokens=0, output_tokens=0)
    assert spend == 0.0
