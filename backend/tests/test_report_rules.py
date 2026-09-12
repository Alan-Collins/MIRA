"""The definitions every manager report shares.

Each rule here used to be re-derived, slightly differently, inside the table
that needed it — which is how one student could be "mastered" in one section,
"misconception" in another and "no mastery" in a third. They are pure functions
over evidence so a table cannot quietly grow its own variant.
"""

from __future__ import annotations

from itertools import count

from mira.manager.report_rules import (
    best_criterion_statuses,
    criterion_progress,
    demonstration,
    display_trend,
    find_regressions,
    open_misconceptions,
)
from mira.storage.evidence_repository import LearningEvidenceEvent

_ids = count(1)


def _event(
    status: str,
    *,
    user_id: str = "1",
    objective_id: int | None = 10,
    criterion_id: int | None = 100,
    conv_id: str | None = "conv-a",
    created_at: str = "2026-08-01T10:00:00+00:00",
    confidence: str = "high",
    assistance: str | None = None,
    event_uid: str | None = None,
    resolves: str | None = None,
) -> LearningEvidenceEvent:
    event_id = next(_ids)
    return LearningEvidenceEvent(
        id=event_id,
        event_uid=event_uid or f"ev-{event_id}",
        user_id=user_id,
        course_run_id=1,
        objective_id=objective_id,
        criterion_id=criterion_id,
        exercise_id=5,
        conv_id=conv_id,
        session_id=None,
        status=status,
        evidence_kind="student_statement",
        evidence_excerpt="x",
        interpretation="y",
        confidence=confidence,
        source_json={"assistance_context": assistance} if assistance else {},
        created_at=created_at,
        resolves_event_uid=resolves,
    )


# ── best status per criterion ────────────────────────────────────────────────


def test_best_status_is_the_highest_reached_in_any_session():
    events = [
        _event("partial", conv_id="first"),
        _event("mastered", conv_id="second"),
        _event("struggling", conv_id="third", created_at="2026-08-09T00:00:00+00:00"),
    ]
    assert best_criterion_statuses(events, {100}) == {100: "mastered"}


def test_a_later_not_observed_never_erases_what_was_shown():
    events = [
        _event("mastered"),
        _event("not_observed", created_at="2026-08-09T00:00:00+00:00"),
    ]
    assert best_criterion_statuses(events, {100}) == {100: "mastered"}


def test_a_misconception_does_not_replace_the_criterion_evidence():
    """It is reported in its own column; letting it win here is how a student
    who demonstrated the idea came to read as having shown nothing."""
    events = [
        _event("mastered"),
        _event("misconception", created_at="2026-08-09T00:00:00+00:00"),
    ]
    assert best_criterion_statuses(events, {100}) == {100: "mastered"}


def test_mastery_shown_with_mentor_help_counts_as_partial():
    events = [_event("mastered", assistance="mentor_popup")]
    assert best_criterion_statuses(events, {100}) == {100: "partial"}


def test_untargeted_criteria_are_ignored():
    events = [_event("mastered", criterion_id=999)]
    assert best_criterion_statuses(events, {100}) == {}


# ── demonstrated all / some / none ───────────────────────────────────────────


def test_demonstration_is_all_only_when_every_targeted_criterion_is_mastered():
    assert demonstration({100: "mastered", 101: "mastered"}, {100, 101}) == "all"
    assert demonstration({100: "mastered"}, {100, 101}) == "some"
    assert demonstration({100: "partial"}, {100}) == "some"


def test_struggling_alone_is_nothing_demonstrated():
    assert demonstration({100: "struggling"}, {100}) == "none"
    assert demonstration({}, {100}) == "none"


def test_demonstration_is_undefined_for_an_exercise_that_targets_nothing():
    assert demonstration({}, set()) is None


# ── criterion progress (the objective roll-up without the misconception override)


def test_progress_counts_mastered_criteria_against_the_whole_rubric():
    progress = criterion_progress([100, 101, 102], {100: "mastered", 101: "partial"})
    assert progress == {"status": "partial", "mastered": 1, "total": 3}


def test_progress_is_mastered_only_when_every_criterion_is():
    assert criterion_progress([100, 101], {100: "mastered", 101: "mastered"})["status"] == "mastered"


def test_progress_is_struggling_when_nothing_better_is_held():
    assert criterion_progress([100, 101], {100: "struggling"})["status"] == "struggling"
    assert criterion_progress([100], {})["status"] == "not_observed"


def test_progress_ignores_the_legacy_statuses_a_criterion_row_can_carry():
    progress = criterion_progress([100, 101], {100: "insufficient_evidence", 101: "misconception"})
    assert progress["status"] == "struggling"
    assert progress["mastered"] == 0


# ── open misconceptions ──────────────────────────────────────────────────────


def test_a_misconception_is_open_until_something_resolves_it():
    opened = _event("misconception", event_uid="m1")
    other = _event("misconception", event_uid="m2")
    resolution = _event("misconception_resolved", resolves="m1")
    assert [e.event_uid for e in open_misconceptions([opened, other, resolution])] == ["m2"]


# ── regressions ──────────────────────────────────────────────────────────────


def test_mastery_and_a_misconception_in_one_session_is_not_a_regression():
    """The production case: the exercise drew out the idea and a wrong belief
    in the same conversation. Nothing was held and then lost."""
    events = [
        _event("mastered", conv_id="s1"),
        _event("misconception", conv_id="s1", created_at="2026-08-01T10:05:00+00:00"),
    ]
    assert find_regressions(events) == {}


def test_a_high_confidence_contradiction_in_a_later_session_is_a_regression():
    earned = _event("mastered", conv_id="s1")
    lost = _event("struggling", conv_id="s2", created_at="2026-08-05T00:00:00+00:00")
    assert find_regressions([earned, lost]) == {("1", 10): (earned, lost)}


def test_a_low_confidence_contradiction_does_not_unseat_earlier_mastery():
    events = [
        _event("mastered", conv_id="s1"),
        _event("misconception", conv_id="s2", confidence="medium",
               created_at="2026-08-05T00:00:00+00:00"),
    ]
    assert find_regressions(events) == {}


def test_a_resolved_misconception_is_no_longer_a_regression():
    events = [
        _event("mastered", conv_id="s1"),
        _event("misconception", conv_id="s2", event_uid="m1",
               created_at="2026-08-05T00:00:00+00:00"),
        _event("misconception_resolved", conv_id="s3", resolves="m1",
               created_at="2026-08-07T00:00:00+00:00"),
    ]
    assert find_regressions(events) == {}


def test_struggling_that_was_recovered_from_is_no_longer_a_regression():
    events = [
        _event("mastered", conv_id="s1"),
        _event("struggling", conv_id="s2", created_at="2026-08-05T00:00:00+00:00"),
        _event("mastered", conv_id="s3", created_at="2026-08-07T00:00:00+00:00"),
    ]
    assert find_regressions(events) == {}


def test_mastery_earned_only_with_help_is_not_mastery_that_can_be_lost():
    events = [
        _event("mastered", conv_id="s1", assistance="mentor_standalone"),
        _event("struggling", conv_id="s2", created_at="2026-08-05T00:00:00+00:00"),
    ]
    assert find_regressions(events) == {}


def test_struggling_on_a_different_criterion_does_not_contradict_mastery():
    events = [
        _event("mastered", conv_id="s1", criterion_id=100),
        _event("struggling", conv_id="s2", criterion_id=101,
               created_at="2026-08-05T00:00:00+00:00"),
    ]
    assert find_regressions(events) == {}


# ── the trend chip a report shows ────────────────────────────────────────────


def test_a_stored_regression_the_report_rule_rejects_reads_by_progress():
    assert display_trend("regression", regressed=False, progress_status="mastered") == "stable"
    assert display_trend("regression", regressed=False, progress_status="partial") == "declining"


def test_a_report_regression_always_reads_as_one():
    assert display_trend("improving", regressed=True, progress_status="partial") == "regression"


def test_other_stored_trends_pass_through():
    assert display_trend("improving", regressed=False, progress_status="partial") == "improving"
