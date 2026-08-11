"""The student spend limit: config parsing and per-period spend computation."""

from __future__ import annotations

from datetime import datetime, timezone

import aiosqlite
import pytest

from mira.storage.usage_repository import UsageRepository
from mira.usage.spend_limit import (
    DEFAULT_SPEND_LIMIT_USD,
    SPEND_LIMIT_CONFIG_KEY,
    SPEND_LIMIT_PERIOD_CONFIG_KEY,
    SpendLimit,
    compute_period_spend,
    load_spend_limit,
)


class FakeConfigRepo:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self._values = dict(values or {})

    async def get(self, key: str) -> str | None:
        return self._values.get(key)


async def _usage_repo(tmp_path) -> UsageRepository:
    conn = await aiosqlite.connect(tmp_path / "usage.db")
    await conn.execute("""
        CREATE TABLE llm_usage (
            user_id INTEGER NOT NULL, date TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '', label TEXT NOT NULL DEFAULT '',
            batch INTEGER NOT NULL DEFAULT 0,
            input_tokens INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            cache_read_tokens INTEGER NOT NULL DEFAULT 0,
            cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, date, model, label, batch)
        )
    """)
    await conn.commit()
    return UsageRepository(conn)


# Sonnet default prices: input $3, output $15, cache write $3.75, cache read $0.30 per MTok.
_PRICE_CONFIG = {
    "llm_price_input": "3.00",
    "llm_price_output": "15.00",
    "llm_price_cache_write": "3.75",
    "llm_price_cache_read": "0.30",
    "llm_price_batch_input": "1.50",
    "llm_price_batch_output": "7.50",
    "llm_price_batch_cache_write": "1.875",
    "llm_price_batch_cache_read": "0.15",
}


# --- load_spend_limit ------------------------------------------------------


async def test_spend_limit_defaults() -> None:
    limit = await load_spend_limit(FakeConfigRepo())
    assert limit == SpendLimit(amount_usd=DEFAULT_SPEND_LIMIT_USD, period="day")


async def test_spend_limit_reads_amount_and_period() -> None:
    limit = await load_spend_limit(FakeConfigRepo({
        SPEND_LIMIT_CONFIG_KEY: "12.5",
        SPEND_LIMIT_PERIOD_CONFIG_KEY: "week",
    }))
    assert (limit.amount_usd, limit.period) == (12.5, "week")


async def test_zero_limit_means_unlimited() -> None:
    limit = await load_spend_limit(FakeConfigRepo({SPEND_LIMIT_CONFIG_KEY: "0"}))
    assert limit.amount_usd == 0.0
    assert limit.enforced is False


async def test_unparseable_limit_falls_back_to_the_default() -> None:
    """A corrupt row must not silently remove the limit."""
    limit = await load_spend_limit(FakeConfigRepo({SPEND_LIMIT_CONFIG_KEY: "lots"}))
    assert limit.amount_usd == DEFAULT_SPEND_LIMIT_USD


async def test_negative_limit_falls_back_to_the_default() -> None:
    limit = await load_spend_limit(FakeConfigRepo({SPEND_LIMIT_CONFIG_KEY: "-3"}))
    assert limit.amount_usd == DEFAULT_SPEND_LIMIT_USD


async def test_unknown_period_falls_back_to_day() -> None:
    limit = await load_spend_limit(
        FakeConfigRepo({SPEND_LIMIT_PERIOD_CONFIG_KEY: "fortnight"})
    )
    assert limit.period == "day"


# --- compute_period_spend --------------------------------------------------


async def test_period_spend_prices_the_current_day(tmp_path) -> None:
    usage = await _usage_repo(tmp_path)
    await usage.increment_usage(
        user_id=1, date="2026-08-11", model="m",
        input_tokens=1_000_000, output_tokens=100_000, label="student",
    )
    result = await compute_period_spend(
        user_id=1,
        usage_repo=usage,
        config_repo=FakeConfigRepo({**_PRICE_CONFIG, SPEND_LIMIT_CONFIG_KEY: "5"}),
        at=datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc),
    )
    # 1M input @ $3 + 100k output @ $15/M = 3.00 + 1.50
    assert result.spend_usd == pytest.approx(4.50)
    assert result.percent_used == 90
    assert result.period_start == "2026-08-11"
    assert result.over_limit is False


async def test_period_spend_ignores_earlier_days_of_the_week_when_daily(tmp_path) -> None:
    usage = await _usage_repo(tmp_path)
    for date in ("2026-08-10", "2026-08-11"):
        await usage.increment_usage(
            user_id=1, date=date, model="m", input_tokens=1_000_000, output_tokens=0,
        )
    result = await compute_period_spend(
        user_id=1, usage_repo=usage,
        config_repo=FakeConfigRepo({**_PRICE_CONFIG, SPEND_LIMIT_CONFIG_KEY: "5"}),
        at=datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc),
    )
    assert result.spend_usd == pytest.approx(3.00)


async def test_weekly_period_counts_from_monday(tmp_path) -> None:
    usage = await _usage_repo(tmp_path)
    for date in ("2026-08-09", "2026-08-10", "2026-08-11"):  # Sun, Mon, Tue
        await usage.increment_usage(
            user_id=1, date=date, model="m", input_tokens=1_000_000, output_tokens=0,
        )
    result = await compute_period_spend(
        user_id=1, usage_repo=usage,
        config_repo=FakeConfigRepo({
            **_PRICE_CONFIG,
            SPEND_LIMIT_CONFIG_KEY: "20",
            SPEND_LIMIT_PERIOD_CONFIG_KEY: "week",
        }),
        at=datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc),
    )
    # Sunday the 9th belongs to the previous week.
    assert result.spend_usd == pytest.approx(6.00)
    assert result.period_start == "2026-08-10"
    assert result.period == "week"


async def test_batch_tokens_are_priced_at_the_batch_rates(tmp_path) -> None:
    usage = await _usage_repo(tmp_path)
    await usage.increment_usage(
        user_id=1, date="2026-08-11", model="m",
        input_tokens=1_000_000, output_tokens=0, label="pipeline", batch=True,
    )
    result = await compute_period_spend(
        user_id=1, usage_repo=usage,
        config_repo=FakeConfigRepo({**_PRICE_CONFIG, SPEND_LIMIT_CONFIG_KEY: "5"}),
        at=datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc),
    )
    assert result.spend_usd == pytest.approx(1.50)


async def test_period_spend_uses_the_configured_timezone(tmp_path) -> None:
    """01:00 UTC on the 12th is still the 11th in New York, so it's the same day."""
    usage = await _usage_repo(tmp_path)
    await usage.increment_usage(
        user_id=1, date="2026-08-11", model="m", input_tokens=1_000_000, output_tokens=0,
    )
    config = FakeConfigRepo({
        **_PRICE_CONFIG,
        SPEND_LIMIT_CONFIG_KEY: "5",
        "usage_timezone": "America/New_York",
    })
    result = await compute_period_spend(
        user_id=1, usage_repo=usage, config_repo=config,
        at=datetime(2026, 8, 12, 1, 0, tzinfo=timezone.utc),
    )
    assert result.period_start == "2026-08-11"
    assert result.spend_usd == pytest.approx(3.00)
    assert result.timezone_name == "America/New_York"


async def test_over_limit_is_true_once_spend_reaches_the_limit(tmp_path) -> None:
    usage = await _usage_repo(tmp_path)
    await usage.increment_usage(
        user_id=1, date="2026-08-11", model="m", input_tokens=1_000_000, output_tokens=0,
    )
    result = await compute_period_spend(
        user_id=1, usage_repo=usage,
        config_repo=FakeConfigRepo({**_PRICE_CONFIG, SPEND_LIMIT_CONFIG_KEY: "3"}),
        at=datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc),
    )
    assert result.over_limit is True
    assert result.percent_used == 100


async def test_unlimited_limit_is_never_over(tmp_path) -> None:
    usage = await _usage_repo(tmp_path)
    await usage.increment_usage(
        user_id=1, date="2026-08-11", model="m", input_tokens=9_000_000, output_tokens=0,
    )
    result = await compute_period_spend(
        user_id=1, usage_repo=usage,
        config_repo=FakeConfigRepo({**_PRICE_CONFIG, SPEND_LIMIT_CONFIG_KEY: "0"}),
        at=datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc),
    )
    assert result.over_limit is False
    assert result.limit_usd == 0.0
    assert result.percent_used == 0


async def test_no_usage_yields_zero_spend(tmp_path) -> None:
    usage = await _usage_repo(tmp_path)
    result = await compute_period_spend(
        user_id=1, usage_repo=usage,
        config_repo=FakeConfigRepo({**_PRICE_CONFIG, SPEND_LIMIT_CONFIG_KEY: "5"}),
        at=datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc),
    )
    assert (result.spend_usd, result.percent_used) == (0.0, 0)
