"""Pure roll-up of the assessed completion signal for an exercise card.

Mirrors the summarizer's completion precedence and its session scoping, so the
card's second indicator never disagrees with the verdict the pipeline persisted.
"""

from __future__ import annotations

import json

from mira.exercise.state_aggregation import completion_summary
from mira.storage.evidence_repository import LearningEvidenceEvent
from mira.storage.exercise_repository import Exercise


def _exercise(**overrides) -> Exercise:
    base = dict(
        id=1,
        kind="pair_coding",
        title="Ex",
        description=None,
        manager_prompt=None,
        topics=None,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )
    base.update(overrides)
    return Exercise(**base)


def _event(
    *,
    criterion_id: int | None = None,
    status: str = "partial",
    outcome: str | None = None,
    conv_id: str = "conv-1",
    created_at: str = "2026-01-01T00:00:00+00:00",
    event_id: int = 1,
    topic_uid: str | None = None,
    topic_status: str | None = None,
    popup: bool = False,
) -> LearningEvidenceEvent:
    source: dict = {"pipeline": "learning_evidence"}
    if outcome is not None:
        source["exercise_outcome"] = {"status": outcome, "rationale": "r"}
    if topic_uid is not None:
        source["ta_topic_uid"] = topic_uid
        source["ta_topic_status"] = topic_status
    if popup:
        source["assistance_context"] = "mentor_popup"
    return LearningEvidenceEvent(
        id=event_id,
        event_uid=f"ev_{event_id}",
        user_id="u1",
        course_run_id=None,
        objective_id=None,
        criterion_id=criterion_id,
        exercise_id=1,
        conv_id=conv_id,
        session_id="s1",
        status=status,
        evidence_kind="objective_evidence",
        evidence_excerpt="x",
        interpretation="y",
        confidence="high",
        source_json=source,
        created_at=created_at,
    )


def _summary(exercise, events, selected=frozenset(), targeted=frozenset()):
    return completion_summary(
        exercise,
        events,
        selected_criterion_ids=set(selected),
        targeted_criterion_ids=set(targeted),
    )


# ---------------------------------------------------------------------------
# nothing to assess
# ---------------------------------------------------------------------------


def test_exercise_with_no_criteria_and_no_hidden_tests_is_not_applicable():
    summary = _summary(_exercise(), [])
    assert summary.state == "not_applicable"
    assert (summary.met_count, summary.total_count) == (0, 0)


def test_not_applicable_even_when_the_llm_recorded_an_outcome():
    # No completion definition means only the extractor's unanchored narrative
    # verdict exists; the card must not present that as an assessed result.
    assert _summary(_exercise(), [_event(outcome="completed")]).state == "not_applicable"


# ---------------------------------------------------------------------------
# ticked completion criteria — highest precedence, session-scoped
# ---------------------------------------------------------------------------


def test_ticked_criteria_all_met_in_one_session():
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a", "b"]))
    events = [
        _event(criterion_id=10, status="partial", event_id=1),
        _event(criterion_id=11, status="mastered", event_id=2),
    ]
    summary = _summary(ex, events, selected={10, 11})
    assert summary.state == "met"
    assert (summary.met_count, summary.total_count) == (2, 2)


def test_ticked_criteria_partly_met():
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a", "b", "c"]))
    summary = _summary(ex, [_event(criterion_id=10)], selected={10, 11, 12})
    assert summary.state == "partial"
    assert (summary.met_count, summary.total_count) == (1, 3)


def test_ticked_criteria_none_met():
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a"]))
    summary = _summary(ex, [], selected={10})
    assert summary.state == "none"
    assert (summary.met_count, summary.total_count) == (0, 1)


def test_misconception_does_not_count_as_met():
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a"]))
    events = [_event(criterion_id=10, status="misconception")]
    assert _summary(ex, events, selected={10}).state == "none"


def test_ticked_criteria_beat_hidden_tests():
    # _apply_criterion_linked_completion runs last in the summarizer and wins.
    ex = _exercise(
        hidden_tests="assert True",
        completion_criterion_uids_json=json.dumps(["a", "b"]),
    )
    events = [_event(criterion_id=10, outcome="completed")]
    assert _summary(ex, events, selected={10, 11}).state == "partial"


# ---------------------------------------------------------------------------
# session scoping — completion means "in one attempt"
# ---------------------------------------------------------------------------


def test_criteria_met_across_separate_attempts_do_not_add_up():
    """Hit A in one attempt and B in another and the exercise is not complete —
    the student never demonstrated both in a single sitting."""
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a", "b"]))
    events = [
        _event(criterion_id=10, conv_id="conv-old", event_id=1,
               created_at="2026-01-01T00:00:00+00:00"),
        _event(criterion_id=11, conv_id="conv-new", event_id=2,
               created_at="2026-01-02T00:00:00+00:00"),
    ]
    summary = _summary(ex, events, selected={10, 11})
    assert summary.state == "partial"
    assert summary.met_count == 1


def test_the_latest_attempt_is_the_one_reported():
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a", "b"]))
    events = [
        # An earlier complete attempt, then a fresh restart that has only just begun.
        _event(criterion_id=10, conv_id="old", event_id=1, created_at="2026-01-01T00:00:00+00:00"),
        _event(criterion_id=11, conv_id="old", event_id=2, created_at="2026-01-01T00:01:00+00:00"),
        _event(criterion_id=10, conv_id="new", event_id=3, created_at="2026-01-02T00:00:00+00:00"),
    ]
    summary = _summary(ex, events, selected={10, 11})
    assert summary.state == "partial"
    assert summary.met_count == 1


def test_multiple_passes_over_one_session_accumulate():
    # Incremental re-summarisation of a growing conversation is one attempt.
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a", "b"]))
    events = [
        _event(criterion_id=10, conv_id="conv-1", event_id=1, created_at="2026-01-01T00:00:00+00:00"),
        _event(criterion_id=11, conv_id="conv-1", event_id=2, created_at="2026-01-01T00:30:00+00:00"),
    ]
    assert _summary(ex, events, selected={10, 11}).state == "met"


def test_popup_mentor_evidence_does_not_become_the_latest_attempt():
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a", "b"]))
    events = [
        _event(criterion_id=10, conv_id="conv-1", event_id=1, created_at="2026-01-01T00:00:00+00:00"),
        _event(criterion_id=11, conv_id="conv-1", event_id=2, created_at="2026-01-01T00:01:00+00:00"),
        _event(criterion_id=10, conv_id="mentor-popup-1", event_id=3,
               created_at="2026-01-01T00:02:00+00:00", popup=True),
    ]
    assert _summary(ex, events, selected={10, 11}).state == "met"


# ---------------------------------------------------------------------------
# hidden tests / predict-run — binary, read back from the persisted outcome
# ---------------------------------------------------------------------------


def test_hidden_tests_exercise_uses_the_recorded_outcome():
    ex = _exercise(hidden_tests="assert True")
    assert _summary(ex, [_event(outcome="completed")]).state == "met"
    assert _summary(ex, [_event(outcome="in_progress")]).state == "none"


def test_hidden_tests_beat_the_targeted_criteria_fallback():
    ex = _exercise(hidden_tests="assert True")
    events = [_event(criterion_id=10, outcome="in_progress")]
    # Criteria were met, but the tests did not pass: the task is not done.
    assert _summary(ex, events, targeted={10}).state == "none"


def test_assessed_exercise_with_no_evidence_yet_is_none():
    assert _summary(_exercise(hidden_tests="assert True"), []).state == "none"


def test_latest_outcome_wins_over_an_earlier_one():
    ex = _exercise(hidden_tests="assert True")
    events = [
        _event(outcome="completed", event_id=1, created_at="2026-01-01T00:00:00+00:00"),
        _event(outcome="in_progress", event_id=2, created_at="2026-01-02T00:00:00+00:00"),
    ]
    assert _summary(ex, events).state == "none"


def test_popup_outcome_does_not_override_the_attempt_verdict():
    # A popup mentor chat is not an attempt at the exercise, and its pass sees no
    # hidden-test run, so it always reports `in_progress`. Asking the mentor a
    # question after passing the tests must not un-complete the card.
    ex = _exercise(hidden_tests="assert True")
    events = [
        _event(outcome="completed", event_id=1, created_at="2026-01-01T00:00:00+00:00"),
        _event(outcome="in_progress", event_id=2, conv_id="mentor-popup-1",
               created_at="2026-01-02T00:00:00+00:00", popup=True),
    ]
    assert _summary(ex, events).state == "met"


def test_popup_outcome_alone_cannot_complete_an_exercise():
    # The reverse direction: predict-run's normalizer no-ops on a popup pass, so
    # whatever the model says about a mentor chat survives unchecked.
    ex = _exercise(kind="predict_run", prediction_items_json=json.dumps([{"item_uid": "i1"}]))
    events = [_event(outcome="completed", conv_id="mentor-popup-1", popup=True)]
    assert _summary(ex, events).state == "none"


def test_predict_run_with_items_is_assessed():
    ex = _exercise(kind="predict_run", prediction_items_json=json.dumps([{"item_uid": "i1"}]))
    assert _summary(ex, [_event(outcome="completed")]).state == "met"


# ---------------------------------------------------------------------------
# targeted-criteria fallback — used only where nothing else applies
# ---------------------------------------------------------------------------


def test_targeted_criteria_fill_in_when_there_is_no_other_definition():
    ex = _exercise()  # no ticks, no hidden tests
    events = [_event(criterion_id=10, status="partial")]
    summary = _summary(ex, events, targeted={10, 11})
    assert summary.state == "partial"
    assert (summary.met_count, summary.total_count) == (1, 2)


def test_targeted_criteria_fallback_all_met():
    ex = _exercise()
    events = [
        _event(criterion_id=10, status="mastered", event_id=1),
        _event(criterion_id=11, status="partial", event_id=2),
    ]
    assert _summary(ex, events, targeted={10, 11}).state == "met"


def test_targeted_criteria_fallback_is_session_scoped_too():
    ex = _exercise()
    events = [
        _event(criterion_id=10, conv_id="old", event_id=1, created_at="2026-01-01T00:00:00+00:00"),
        _event(criterion_id=11, conv_id="new", event_id=2, created_at="2026-01-02T00:00:00+00:00"),
    ]
    assert _summary(ex, events, targeted={10, 11}).state == "partial"


def test_pair_coding_without_hidden_tests_falls_back_to_targeted_criteria():
    # Hidden tests are optional for pair coding (unlike broken_code, where the
    # create route requires them), so this is the gap the fallback exists to fill.
    ex = _exercise(kind="pair_coding")
    assert _summary(ex, [_event(criterion_id=10)], targeted={10}).state == "met"


def test_exercise_targeting_no_criteria_stays_not_applicable():
    # Custom / mentor-created exercises carry no objectives at all.
    assert _summary(_exercise(), [_event(outcome="completed")]).state == "not_applicable"


# ---------------------------------------------------------------------------
# TA office hours — rolled up across topic sessions, not across attempts
# ---------------------------------------------------------------------------


def _ta_exercise(*uids: str) -> Exercise:
    return _exercise(
        kind="ta_office_hours",
        ta_topics_json=json.dumps([{"uid": uid} for uid in uids]),
    )


def test_ta_office_hours_rolls_up_every_configured_topic():
    ex = _ta_exercise("t1", "t2")
    events = [
        _event(topic_uid="t1", topic_status="complete", conv_id="c1", event_id=1),
        _event(topic_uid="t2", topic_status="complete", conv_id="c2", event_id=2),
    ]
    summary = _summary(ex, events)
    assert summary.state == "met"
    assert (summary.met_count, summary.total_count) == (2, 2)


def test_ta_office_hours_partial_when_one_topic_is_outstanding():
    # A single topic session can never complete a multi-topic exercise, which is
    # why this axis rolls up across topics rather than reporting one session.
    ex = _ta_exercise("t1", "t2")
    events = [_event(topic_uid="t1", topic_status="complete", conv_id="c1")]
    summary = _summary(ex, events)
    assert summary.state == "partial"
    assert (summary.met_count, summary.total_count) == (1, 2)


def test_ta_office_hours_untouched_is_none():
    summary = _summary(_ta_exercise("t1", "t2"), [])
    assert summary.state == "none"
    assert (summary.met_count, summary.total_count) == (0, 2)


def test_ta_topic_uses_its_latest_session():
    ex = _ta_exercise("t1")
    events = [
        _event(topic_uid="t1", topic_status="complete", conv_id="c1", event_id=1,
               created_at="2026-01-01T00:00:00+00:00"),
        _event(topic_uid="t1", topic_status="incomplete", conv_id="c2", event_id=2,
               created_at="2026-01-02T00:00:00+00:00"),
    ]
    assert _summary(ex, events).state == "none"


def test_ta_rollup_ignores_popup_completion_signals():
    # The popup pass is handed the exercise's topics with no topic binding, so it
    # can score an expected answer it has no standing to judge — in either
    # direction. Neither may reach the card.
    ex = _ta_exercise("t1")
    events = [
        _event(topic_uid="t1", topic_status="complete", conv_id="c1", event_id=1,
               created_at="2026-01-01T00:00:00+00:00"),
        _event(topic_uid="t1", topic_status="incomplete", conv_id="mentor-popup-1",
               event_id=2, created_at="2026-01-02T00:00:00+00:00", popup=True),
    ]
    assert _summary(ex, events).state == "met"


def test_popup_completion_signal_alone_cannot_complete_a_topic():
    ex = _ta_exercise("t1")
    events = [
        _event(topic_uid="t1", topic_status="complete", conv_id="mentor-popup-1",
               popup=True),
    ]
    assert _summary(ex, events).state == "none"


def test_ta_ignores_topics_that_are_no_longer_configured():
    ex = _ta_exercise("t1")
    events = [
        _event(topic_uid="t1", topic_status="complete", conv_id="c1", event_id=1),
        _event(topic_uid="removed", topic_status="incomplete", conv_id="c2", event_id=2),
    ]
    assert _summary(ex, events).state == "met"


# ---------------------------------------------------------------------------
# robustness
# ---------------------------------------------------------------------------


def test_malformed_source_json_is_tolerated():
    ex = _exercise(hidden_tests="assert True")
    event = _event()
    object.__setattr__(event, "source_json", "not-a-dict")
    assert _summary(ex, [event]).state == "none"
