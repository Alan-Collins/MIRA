"""When a student's usage meter resets.

Usage rows are keyed by a **local calendar date** in the deployment's usage
timezone (``llm_usage.date``), not by a UTC date: a student's day should roll
over at their midnight, and a row is the smallest unit the table can express, so
the boundary has to be baked in at record time. Everything that needs "which day
is it" — recording usage, the spend limit, the student's usage widget — goes
through :func:`usage_date` and :func:`period_start_date` so all three agree.

The timezone is resolved from the ``usage_timezone`` config key, defaulting to
the course run's own timezone (the one already used for module availability) and
falling back to UTC when there is no unambiguous answer.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

if TYPE_CHECKING:
    from ..storage.config_repository import ConfigRepository

logger = logging.getLogger(__name__)

USAGE_TIMEZONE_CONFIG_KEY = "usage_timezone"
DEFAULT_USAGE_TIMEZONE = "UTC"

# The periods a spend limit can be enforced over.
SPEND_LIMIT_PERIODS: tuple[str, ...] = ("day", "week")
DEFAULT_SPEND_LIMIT_PERIOD = "day"


def usage_date(at: datetime, tz: ZoneInfo) -> str:
    """The local calendar date (ISO) that ``at`` falls on in ``tz``."""
    return at.astimezone(tz).date().isoformat()


def period_start_date(at: datetime, tz: ZoneInfo, period: str) -> str:
    """First local date of the current ``period``.

    A week starts Monday 00:00 local — so the whole of Sunday still counts
    against the week that began six days earlier. An unrecognized period is
    treated as a day, which is the shorter (safer) window.
    """
    local = at.astimezone(tz).date()
    if period == "week":
        local = local - timedelta(days=local.weekday())
    return local.isoformat()


def percent_used(spend_usd: float, limit_usd: float) -> int:
    """``spend`` as a whole-number percentage of ``limit``, rounded half up.

    Deliberately not clamped: a turn that starts under the limit can finish over
    it, and reporting 100% for someone at 140% would misdescribe why they are
    blocked. Callers clamp the *bar*, not the number.
    """
    if limit_usd <= 0:
        return 0
    ratio = Decimal(str(spend_usd)) / Decimal(str(limit_usd)) * 100
    return int(ratio.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _valid_zone(name: str | None) -> str | None:
    if not name or not name.strip():
        return None
    try:
        ZoneInfo(name.strip())
    except (ZoneInfoNotFoundError, ValueError):
        return None
    return name.strip()


async def _course_run_timezone(course_repo) -> str | None:
    """The timezone of the published course run, or of the only run there is.

    Several published runs in different zones have no single right answer, so
    that case defers to the explicit config key (and, failing that, UTC).
    """
    if course_repo is None:
        return None
    try:
        runs = await course_repo.list_runs()
    except Exception:  # noqa: BLE001 - a usage date must never fail on course state
        logger.debug("could not read course runs for the usage timezone", exc_info=True)
        return None
    published = [r for r in runs if getattr(r, "published", False)]
    candidates = published or (list(runs) if len(runs) == 1 else [])
    for run in candidates:
        zone = _valid_zone(getattr(run, "timezone", None))
        if zone is not None:
            return zone
    return None


async def resolve_usage_timezone_name(
    config_repo: "ConfigRepository | None", course_repo=None
) -> str:
    """Config key → course run → UTC. Invalid values fall through, never raise."""
    if config_repo is not None:
        configured = _valid_zone(await config_repo.get(USAGE_TIMEZONE_CONFIG_KEY))
        if configured is not None:
            return configured
    from_course = await _course_run_timezone(course_repo)
    return from_course or DEFAULT_USAGE_TIMEZONE


async def resolve_usage_timezone(
    config_repo: "ConfigRepository | None", course_repo=None
) -> ZoneInfo:
    return ZoneInfo(await resolve_usage_timezone_name(config_repo, course_repo))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
