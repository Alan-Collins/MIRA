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
from mira.storage.evidence_repository import LearningEvidenceEvent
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


# ---------------------------------------------------------------------------
# the checks are the *only* completion definition
# ---------------------------------------------------------------------------
#
# For every other kind, ticking completion criteria replaces the deterministic
# verdict with an LLM-judged one. Here that would discard the one honest signal:
# the student is never told which checks failed, so there is no reliable
# narrative for an extractor to read. Authoring refuses to store ticks now, but a
# row saved before that — or arriving through a course import — must not be able
# to outrank the checks either.


def _passing_event(**overrides):
    base = dict(
        id=1, event_uid="ev_1", user_id="u1", course_run_id=None, objective_id=None,
        criterion_id=None, exercise_id=1, conv_id="aidev-1", session_id="s1",
        status="partial", evidence_kind="objective_evidence", evidence_excerpt="x",
        interpretation="y", confidence="high",
        source_json={"exercise_outcome": {"status": "completed", "rationale": "r"}},
        created_at="2026-01-01T00:00:00+00:00",
    )
    base.update(overrides)
    return LearningEvidenceEvent(**base)


def test_stale_ticked_criteria_cannot_outrank_a_clean_pass():
    summary = completion_summary(
        _exercise(completion_criterion_uids_json=json.dumps(["a", "b"])),
        [_passing_event()],
        selected_criterion_ids={10, 11},
        targeted_criterion_ids={10, 11},
    )
    assert summary.state == "met"


def test_stale_ticked_criteria_cannot_pass_a_failing_submission():
    """The mirror image: criteria demonstrated in conversation are not a
    substitute for a tool that works."""
    summary = completion_summary(
        _exercise(completion_criterion_uids_json=json.dumps(["a"])),
        [_passing_event(source_json={
            "exercise_outcome": {"status": "in_progress", "rationale": "r"},
        }, criterion_id=10)],
        selected_criterion_ids={10},
        targeted_criterion_ids={10},
    )
    assert summary.state == "none"


def test_targeted_objectives_do_not_displace_the_checks():
    """Targeting objectives is how this kind contributes mastery evidence; it
    must not change what 'done' means."""
    summary = completion_summary(
        _exercise(),
        [_passing_event()],
        selected_criterion_ids=set(),
        targeted_criterion_ids={10, 11},
    )
    assert summary.state == "met"
