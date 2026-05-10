"""Centralized date-gating helpers for scheduled course records."""

from __future__ import annotations

from datetime import datetime


def _parse_iso(value: str, now: datetime) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None and now.tzinfo is not None:
        return parsed.replace(tzinfo=now.tzinfo)
    return parsed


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
    if available_from and now < _parse_iso(available_from, now):
        return False, "before_available_from"
    if available_until and now >= _parse_iso(available_until, now):
        return False, "after_available_until"
    return True, "visible"


def assignment_solution_visible(solution_visible_from: str | None, now: datetime) -> bool:
    return bool(solution_visible_from and now >= _parse_iso(solution_visible_from, now))
