"""Deterministic completion and the coverage-gap debrief for ``ai_assisted_dev``.

Completion here is a fact, not a judgement: every configured check passed. It is
computed from a transcript breadcrumb so a refresh, a resumed session, and the
summarizer all read the same source of truth.

The debrief's coverage gap is deliberately the *first* submission's failures.
Semantically diffing a bash probe script against the checks is not computable, but
"what was still wrong when you first said you were done" is — and it is the exact
question the exercise is teaching.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from mira.ai_assisted_dev import (
    all_checks_passed,
    checks_counts,
    checks_marker,
    first_submission_counts,
)
from mira.exercise.state_aggregation import completion_summary
from mira.storage.exercise_repository import Exercise


def _msg(content: str):
    return SimpleNamespace(role="user", content=content)


# ---------------------------------------------------------------------------
# the transcript breadcrumb
# ---------------------------------------------------------------------------

def test_marker_round_trips_its_counts():
    assert checks_counts(checks_marker(3, 7)) == (3, 7)


def test_marker_explains_itself_to_a_grader():
    assert "all checks passed" in checks_marker(7, 7)
    assert "4 still failing" in checks_marker(3, 7)


def test_non_marker_messages_are_ignored():
    assert checks_counts("I think it handles blanks now") is None
    assert checks_counts("") is None


def test_all_checks_passed_detects_a_clean_submission():
    assert all_checks_passed([_msg(checks_marker(3, 7)), _msg(checks_marker(7, 7))])


def test_a_later_failure_does_not_retract_an_earlier_pass():
    """A student who passed and kept experimenting has still shown it works."""
    assert all_checks_passed([_msg(checks_marker(7, 7)), _msg(checks_marker(2, 7))])


def test_no_submission_is_not_completion():
    assert not all_checks_passed([_msg("just chatting")])


def test_first_submission_counts_reads_the_earliest():
    counts = first_submission_counts([
        _msg("chat"), _msg(checks_marker(2, 7)), _msg(checks_marker(7, 7)),
    ])
    assert counts == (2, 7)


def test_first_submission_counts_none_before_any_submission():
    assert first_submission_counts([_msg("chat")]) is None


# ---------------------------------------------------------------------------
# the kind's completion definition
# ---------------------------------------------------------------------------

def _exercise(**overrides) -> Exercise:
    base = dict(
        id=1,
        kind="ai_assisted_dev",
        title="Sequence stats",
        description=None,
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        hidden_checks_json=json.dumps([
            {"check_uid": "hc_1", "label": "empty file", "code": "seqstat e.fa"},
        ]),
    )
    base.update(overrides)
    return Exercise(**base)


def test_configured_checks_give_the_kind_a_completion_definition():
    """Without this the card shows an absent signal forever, even after a pass."""
    summary = completion_summary(_exercise(), [], selected_criterion_ids=set(),
                                 targeted_criterion_ids=set())
    assert summary.state != "not_applicable"


def test_no_checks_means_no_deterministic_verdict():
    """An exercise with no checks has nothing to assess, so it must report an
    absent signal rather than an unmet one."""
    summary = completion_summary(_exercise(hidden_checks_json="[]"), [],
                                 selected_criterion_ids=set(),
                                 targeted_criterion_ids=set())
    assert summary.state == "not_applicable"
