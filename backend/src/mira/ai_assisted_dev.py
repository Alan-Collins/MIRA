"""Shared ai_assisted_dev transcript markers.

A submission records one deterministic, refresh-safe breadcrumb in the transcript:
``[CHECKS <passed>/<total>]``. It is the source of truth for whether the exercise
was completed, and — because it carries the *first* submission's counts as well as
the latest — for how much the student's own probing had missed by the time they
first submitted.

The pattern lives here rather than inside ``chat_service`` so the summarizer reuses
the exact same matcher when it decides completion deterministically, matching the
predict-run precedent instead of duplicating a regex.
"""

from __future__ import annotations

import re

CHECKS_MARKER_RE = re.compile(r"^\[CHECKS (\d+)/(\d+)\]")


def checks_marker(passed: int, total: int) -> str:
    """The server-authored turn recorded after a submission.

    Carries a one-line gloss so a grader reading the transcript understands what
    the counts mean without needing this module.
    """
    verdict = "all checks passed" if passed == total else f"{total - passed} still failing"
    return (
        f"[CHECKS {passed}/{total}] The student submitted for checking: {verdict}. "
        "The student is not shown which checks failed unless they spend a reveal."
    )


def checks_counts(content: str) -> tuple[int, int] | None:
    """``(passed, total)`` for a checks breadcrumb, else None."""
    match = CHECKS_MARKER_RE.match(content or "")
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def all_checks_passed(messages) -> bool:
    """True when any submission in the transcript passed every check.

    Any pass completes the exercise: a student who passed and then kept
    experimenting has still demonstrated the tool works, and a later failing
    submission should not retract that.
    """
    for msg in messages:
        counts = checks_counts(getattr(msg, "content", ""))
        if counts is not None and counts[0] == counts[1] and counts[1] > 0:
            return True
    return False


def first_submission_counts(messages) -> tuple[int, int] | None:
    """``(passed, total)`` for the earliest submission, else None.

    The first submission is the honest measure of the student's own verification:
    whatever failed there is precisely what their probing had not caught before
    they were willing to call the tool done.
    """
    for msg in messages:
        counts = checks_counts(getattr(msg, "content", ""))
        if counts is not None:
            return counts
    return None
