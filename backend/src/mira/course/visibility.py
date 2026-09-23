"""Centralized date-gating helpers for scheduled course records."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def normalize_schedule_timestamp(value: str | None, tz_name: str) -> str | None:
    """Canonicalize a manager-entered schedule timestamp for storage.

    Blank means unset. A naive value (what a ``datetime-local`` picker yields) is
    wall-clock time in the course run's timezone, so it is anchored there rather
    than read as UTC. Anything ``fromisoformat`` cannot parse raises ``ValueError``:
    a free-text date stored once used to break every reader downstream.
    """
    if value is None or not value.strip():
        return None
    parsed = datetime.fromisoformat(value.strip())
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(tz_name))
    return parsed.isoformat()


def parse_schedule_timestamp(value: str | None) -> datetime | None:
    """Read a stored schedule timestamp as an aware datetime, or None.

    Never raises: None for unset *and* for unparseable values, so callers must
    decide what an unreadable date means. Legacy naive values are read as UTC.
    """
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _as_aware(now: datetime) -> datetime:
    return now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)


def is_window_visible(
    *,
    status: str,
    available_from: str | None,
    available_until: str | None,
    archived_at: str | None,
    now: datetime,
) -> tuple[bool, str]:
    if archived_at:
        return False, "archived"
    if status not in {"scheduled", "available"}:
        return False, f"status:{status}"
    now = _as_aware(now)
    start = parse_schedule_timestamp(available_from)
    end = parse_schedule_timestamp(available_until)
    # An unreadable date hides the record rather than guessing at its window.
    if (available_from and start is None) or (available_until and end is None):
        return False, "invalid_date"
    if start is not None and now < start:
        return False, "before_available_from"
    if end is not None and now >= end:
        return False, "after_available_until"
    return True, "visible"


def assignment_solution_visible(solution_visible_from: str | None, now: datetime) -> bool:
    visible_from = parse_schedule_timestamp(solution_visible_from)
    return visible_from is not None and _as_aware(now) >= visible_from
