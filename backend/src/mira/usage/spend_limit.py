"""The student spend limit — one dollar figure, per day or per week.

This replaces the old pair of token caps (``daily_input_token_cap`` /
``daily_output_token_cap``). Two separate token budgets can only ever be reached
one at a time: an output-heavy exercise exhausts the output budget with the
input budget barely touched, so the student is stopped well below the dollar
figure the caps were derived from. A single spend limit, priced from the
manager's own rate card, is the thing a course actually has to control.

``compute_period_spend`` is the single answer to "how much has this student
spent this period" — the enforcement path in ``LLMService`` and the student's
usage widget both call it, so what blocks a turn and what the bar shows can
never disagree.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from ..llm.pricing import load_prices
from .periods import (
    DEFAULT_SPEND_LIMIT_PERIOD,
    SPEND_LIMIT_PERIODS,
    now_utc,
    percent_used,
    period_start_date,
    resolve_usage_timezone_name,
    usage_date,
)

if TYPE_CHECKING:
    from zoneinfo import ZoneInfo

    from ..storage.config_repository import ConfigRepository
    from ..storage.usage_repository import UsageRepository

SPEND_LIMIT_CONFIG_KEY = "student_spend_limit_usd"
SPEND_LIMIT_PERIOD_CONFIG_KEY = "student_spend_limit_period"

# Roughly what the token caps it replaces allowed at Sonnet rates.
DEFAULT_SPEND_LIMIT_USD = 1.50


@dataclass(frozen=True)
class SpendLimit:
    amount_usd: float
    period: str

    @property
    def enforced(self) -> bool:
        """Zero is "unlimited" — the documented way to turn the limit off."""
        return self.amount_usd > 0


@dataclass(frozen=True)
class PeriodSpend:
    """What a student has spent in the current period, and against what limit."""

    spend_usd: float
    limit_usd: float
    period: str
    period_start: str
    timezone_name: str
    percent_used: int

    @property
    def over_limit(self) -> bool:
        return self.limit_usd > 0 and self.spend_usd >= self.limit_usd


async def load_spend_limit(config_repo: "ConfigRepository | None") -> SpendLimit:
    """Read the configured limit, falling back to the default on a bad value.

    An unparseable or negative amount falls back to the *default* rather than to
    "unlimited": a corrupted row should not quietly hand every student an
    unbounded budget.
    """
    if config_repo is None:
        return SpendLimit(DEFAULT_SPEND_LIMIT_USD, DEFAULT_SPEND_LIMIT_PERIOD)

    raw_amount = await config_repo.get(SPEND_LIMIT_CONFIG_KEY)
    try:
        amount = DEFAULT_SPEND_LIMIT_USD if raw_amount is None else float(raw_amount)
    except (TypeError, ValueError):
        amount = DEFAULT_SPEND_LIMIT_USD
    if amount < 0:
        amount = DEFAULT_SPEND_LIMIT_USD

    period = await config_repo.get(SPEND_LIMIT_PERIOD_CONFIG_KEY)
    if period not in SPEND_LIMIT_PERIODS:
        period = DEFAULT_SPEND_LIMIT_PERIOD
    return SpendLimit(amount, period)


async def compute_period_spend(
    *,
    user_id: int,
    usage_repo: "UsageRepository",
    config_repo: "ConfigRepository | None" = None,
    course_repo=None,
    at: datetime | None = None,
    tz: "ZoneInfo | None" = None,
) -> PeriodSpend:
    """Price this student's usage for the current day or week.

    ``tz`` short-circuits timezone resolution for callers that have already
    resolved it (the recording path resolves it every call anyway).
    """
    at = at or now_utc()
    limit = await load_spend_limit(config_repo)
    timezone_name = (
        str(tz) if tz is not None
        else await resolve_usage_timezone_name(config_repo, course_repo)
    )
    if tz is None:
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(timezone_name)

    start = period_start_date(at, tz, limit.period)
    end = usage_date(at, tz)
    prices = await load_prices(config_repo)

    spend = 0.0
    for totals in await usage_repo.totals_in_range(user_id, start, end):
        spend += prices.spend_usd(
            input_tokens=totals.input_tokens,
            output_tokens=totals.output_tokens,
            cache_creation_tokens=totals.cache_creation_tokens,
            cache_read_tokens=totals.cache_read_tokens,
            batch=totals.batch,
        )

    return PeriodSpend(
        spend_usd=spend,
        limit_usd=limit.amount_usd,
        period=limit.period,
        period_start=start,
        timezone_name=timezone_name,
        percent_used=percent_used(spend, limit.amount_usd),
    )
