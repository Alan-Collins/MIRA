"""Day/week usage periods: timezone resolution, boundaries, percentage."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from mira.usage.periods import (
    DEFAULT_USAGE_TIMEZONE,
    USAGE_TIMEZONE_CONFIG_KEY,
    percent_used,
    period_start_date,
    resolve_usage_timezone_name,
    usage_date,
)


class FakeConfigRepo:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self._values = dict(values or {})

    async def get(self, key: str) -> str | None:
        return self._values.get(key)


class FakeRun:
    def __init__(self, timezone: str, published: bool) -> None:
        self.timezone = timezone
        self.published = published


class FakeCourseRepo:
    def __init__(self, runs: list[FakeRun]) -> None:
        self._runs = runs

    async def list_runs(self) -> list[FakeRun]:
        return list(self._runs)


NY = ZoneInfo("America/New_York")


# --- usage_date ------------------------------------------------------------


def test_usage_date_is_the_local_calendar_date() -> None:
    """01:30 UTC on the 12th is still the 11th in New York."""
    at = datetime(2026, 8, 12, 1, 30, tzinfo=timezone.utc)
    assert usage_date(at, NY) == "2026-08-11"


def test_usage_date_in_utc() -> None:
    at = datetime(2026, 8, 12, 1, 30, tzinfo=timezone.utc)
    assert usage_date(at, ZoneInfo("UTC")) == "2026-08-12"


# --- period_start_date -----------------------------------------------------


def test_day_period_starts_today() -> None:
    at = datetime(2026, 8, 12, 1, 30, tzinfo=timezone.utc)
    assert period_start_date(at, NY, "day") == "2026-08-11"


def test_week_period_starts_on_monday() -> None:
    """2026-08-11 is a Tuesday; the week started Monday the 10th."""
    at = datetime(2026, 8, 11, 18, 0, tzinfo=timezone.utc)
    assert period_start_date(at, NY, "week") == "2026-08-10"


def test_week_period_on_monday_starts_that_day() -> None:
    at = datetime(2026, 8, 10, 12, 0, tzinfo=timezone.utc)
    assert period_start_date(at, NY, "week") == "2026-08-10"


def test_week_period_on_sunday_still_starts_the_previous_monday() -> None:
    at = datetime(2026, 8, 16, 12, 0, tzinfo=timezone.utc)
    assert period_start_date(at, NY, "week") == "2026-08-10"


def test_week_boundary_uses_local_midnight_not_utc() -> None:
    """03:00 UTC Monday is still Sunday evening in New York — last week."""
    at = datetime(2026, 8, 10, 3, 0, tzinfo=timezone.utc)
    assert period_start_date(at, NY, "week") == "2026-08-03"
    assert period_start_date(at, ZoneInfo("UTC"), "week") == "2026-08-10"


def test_unknown_period_is_treated_as_a_day() -> None:
    at = datetime(2026, 8, 11, 18, 0, tzinfo=timezone.utc)
    assert period_start_date(at, NY, "fortnight") == "2026-08-11"


# --- percent_used ----------------------------------------------------------


def test_percent_used_rounds_half_up() -> None:
    assert percent_used(0.125, 1.0) == 13
    assert percent_used(0.235, 1.0) == 24


def test_percent_used_of_zero_spend() -> None:
    assert percent_used(0.0, 1.0) == 0


def test_percent_used_can_exceed_one_hundred() -> None:
    """The final call can push a student past the limit; report it honestly."""
    assert percent_used(1.4, 1.0) == 140


def test_percent_used_without_a_limit_is_zero() -> None:
    assert percent_used(5.0, 0.0) == 0


# --- timezone resolution ---------------------------------------------------


async def test_timezone_falls_back_to_utc_with_nothing_configured() -> None:
    name = await resolve_usage_timezone_name(FakeConfigRepo(), None)
    assert name == DEFAULT_USAGE_TIMEZONE


async def test_configured_timezone_wins() -> None:
    name = await resolve_usage_timezone_name(
        FakeConfigRepo({USAGE_TIMEZONE_CONFIG_KEY: "Europe/Dublin"}),
        FakeCourseRepo([FakeRun("America/New_York", True)]),
    )
    assert name == "Europe/Dublin"


async def test_published_course_run_timezone_is_the_default() -> None:
    name = await resolve_usage_timezone_name(
        FakeConfigRepo(),
        FakeCourseRepo([FakeRun("Asia/Tokyo", False), FakeRun("America/New_York", True)]),
    )
    assert name == "America/New_York"


async def test_sole_unpublished_run_supplies_the_timezone() -> None:
    name = await resolve_usage_timezone_name(
        FakeConfigRepo(), FakeCourseRepo([FakeRun("Asia/Tokyo", False)])
    )
    assert name == "Asia/Tokyo"


async def test_several_unpublished_runs_fall_back_to_utc() -> None:
    """With no published run and no single run, there is no course answer."""
    name = await resolve_usage_timezone_name(
        FakeConfigRepo(),
        FakeCourseRepo([FakeRun("Asia/Tokyo", False), FakeRun("Europe/Dublin", False)]),
    )
    assert name == DEFAULT_USAGE_TIMEZONE


async def test_invalid_configured_timezone_falls_through_to_the_course_run() -> None:
    name = await resolve_usage_timezone_name(
        FakeConfigRepo({USAGE_TIMEZONE_CONFIG_KEY: "Mars/Olympus_Mons"}),
        FakeCourseRepo([FakeRun("America/New_York", True)]),
    )
    assert name == "America/New_York"


async def test_a_failing_course_repo_does_not_break_resolution() -> None:
    class Boom:
        async def list_runs(self):
            raise RuntimeError("no course tables yet")

    assert await resolve_usage_timezone_name(FakeConfigRepo(), Boom()) == DEFAULT_USAGE_TIMEZONE


@pytest.mark.parametrize("value", ["", "   "])
async def test_blank_configured_timezone_is_treated_as_unset(value: str) -> None:
    name = await resolve_usage_timezone_name(
        FakeConfigRepo({USAGE_TIMEZONE_CONFIG_KEY: value}),
        FakeCourseRepo([FakeRun("America/New_York", True)]),
    )
    assert name == "America/New_York"
