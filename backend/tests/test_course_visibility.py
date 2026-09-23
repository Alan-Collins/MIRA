from __future__ import annotations

from datetime import datetime, timezone

from mira.course.visibility import assignment_solution_visible, is_window_visible


NOW = datetime(2026, 5, 10, 12, 0, tzinfo=timezone.utc)


def test_window_visible_for_available_status_inside_window() -> None:
    visible, reason = is_window_visible(
        status="available",
        available_from="2026-05-10T11:00:00+00:00",
        available_until="2026-05-10T13:00:00+00:00",
        archived_at=None,
        now=NOW,
    )

    assert visible is True
    assert reason == "visible"


def test_window_hidden_before_available_from() -> None:
    visible, reason = is_window_visible(
        status="scheduled",
        available_from="2026-05-10T13:00:00+00:00",
        available_until=None,
        archived_at=None,
        now=NOW,
    )

    assert visible is False
    assert reason == "before_available_from"


def test_window_hidden_after_available_until() -> None:
    visible, reason = is_window_visible(
        status="available",
        available_from=None,
        available_until="2026-05-10T12:00:00+00:00",
        archived_at=None,
        now=NOW,
    )

    assert visible is False
    assert reason == "after_available_until"


def test_window_hidden_when_archived_even_if_dates_match() -> None:
    visible, reason = is_window_visible(
        status="available",
        available_from=None,
        available_until=None,
        archived_at="2026-05-09T00:00:00+00:00",
        now=NOW,
    )

    assert visible is False
    assert reason == "archived"


def test_assignment_solution_hidden_before_visible_from() -> None:
    assert assignment_solution_visible("2026-05-10T13:00:00+00:00", NOW) is False


def test_assignment_solution_visible_after_visible_from() -> None:
    assert assignment_solution_visible("2026-05-10T11:00:00+00:00", NOW) is True


# ---------------------------------------------------------------------------
# Unparseable stored dates must never raise — one bad row used to take down the
# mentor's whole course-context tool ("Invalid isoformat string: '9/23/2026 06:00'").
# ---------------------------------------------------------------------------


def test_window_hidden_with_invalid_date_instead_of_raising() -> None:
    visible, reason = is_window_visible(
        status="available",
        available_from="9/23/2026 06:00",
        available_until=None,
        archived_at=None,
        now=NOW,
    )

    assert visible is False
    assert reason == "invalid_date"


def test_assignment_solution_hidden_with_invalid_visible_from() -> None:
    assert assignment_solution_visible("10/1/2026 18:00", NOW) is False


def test_naive_timestamp_is_localized_to_the_run_timezone() -> None:
    from mira.course.visibility import normalize_schedule_timestamp

    assert (
        normalize_schedule_timestamp("2026-09-28T23:59", "America/New_York")
        == "2026-09-28T23:59:00-04:00"
    )


def test_offset_timestamp_is_kept_as_given() -> None:
    from mira.course.visibility import normalize_schedule_timestamp

    assert (
        normalize_schedule_timestamp("2026-09-28T23:59:00+00:00", "America/New_York")
        == "2026-09-28T23:59:00+00:00"
    )


def test_blank_timestamp_normalizes_to_none() -> None:
    from mira.course.visibility import normalize_schedule_timestamp

    assert normalize_schedule_timestamp("", "America/New_York") is None
    assert normalize_schedule_timestamp(None, "America/New_York") is None


def test_unparseable_timestamp_is_rejected() -> None:
    import pytest

    from mira.course.visibility import normalize_schedule_timestamp

    with pytest.raises(ValueError):
        normalize_schedule_timestamp("9/23/2026 06:00", "America/New_York")
