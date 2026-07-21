"""Pure roll-up of the manager-side completion signal for an exercise card.

Mirrors the summarizer's completion precedence (criterion-linked wins, then the
per-kind deterministic signal) so the card's second indicator never disagrees
with the verdict the pipeline persisted.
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
    created_at: str = "2026-01-01T00:00:00+00:00",
    event_id: int = 1,
) -> LearningEvidenceEvent:
    source: dict = {"pipeline": "learning_evidence"}
    if outcome is not None:
        source["exercise_outcome"] = {"status": outcome, "rationale": "r"}
    return LearningEvidenceEvent(
        id=event_id,
        event_uid=f"ev_{event_id}",
        user_id="u1",
        course_run_id=None,
        objective_id=None,
        criterion_id=criterion_id,
        exercise_id=1,
        conv_id="c1",
        session_id="s1",
        status=status,
        evidence_kind="objective_evidence",
        evidence_excerpt="x",
        interpretation="y",
        confidence="high",
        source_json=source,
        created_at=created_at,
    )


# ---------------------------------------------------------------------------
# no completion definition at all
# ---------------------------------------------------------------------------


def test_exercise_without_any_completion_definition_is_not_applicable():
    summary = completion_summary(_exercise(), [], selected_criterion_ids=set())
    assert summary.state == "not_applicable"
    assert (summary.met_count, summary.total_count) == (0, 0)


def test_not_applicable_even_when_the_llm_recorded_an_outcome():
    # A pair_coding exercise with no hidden tests and no ticked criteria has only
    # the extractor's unanchored narrative verdict; the card must not present
    # that as an assessed result.
    summary = completion_summary(
        _exercise(), [_event(outcome="completed")], selected_criterion_ids=set()
    )
    assert summary.state == "not_applicable"


# ---------------------------------------------------------------------------
# criterion-linked completion (the only path that yields 'partial')
# ---------------------------------------------------------------------------


def test_criterion_linked_all_met_is_met():
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a", "b"]))
    events = [
        _event(criterion_id=10, status="partial", event_id=1),
        _event(criterion_id=11, status="mastered", event_id=2),
    ]
    summary = completion_summary(ex, events, selected_criterion_ids={10, 11})
    assert summary.state == "met"
    assert (summary.met_count, summary.total_count) == (2, 2)


def test_criterion_linked_some_met_is_partial():
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a", "b", "c"]))
    events = [_event(criterion_id=10, status="partial")]
    summary = completion_summary(ex, events, selected_criterion_ids={10, 11, 12})
    assert summary.state == "partial"
    assert (summary.met_count, summary.total_count) == (1, 3)


def test_criterion_linked_none_met_is_none():
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a"]))
    summary = completion_summary(ex, [], selected_criterion_ids={10})
    assert summary.state == "none"
    assert (summary.met_count, summary.total_count) == (0, 1)


def test_misconception_does_not_count_as_met():
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a"]))
    events = [_event(criterion_id=10, status="misconception")]
    summary = completion_summary(ex, events, selected_criterion_ids={10})
    assert summary.state == "none"
    assert summary.met_count == 0


def test_criterion_linked_ignores_events_for_other_criteria():
    ex = _exercise(completion_criterion_uids_json=json.dumps(["a"]))
    events = [_event(criterion_id=99, status="mastered")]
    summary = completion_summary(ex, events, selected_criterion_ids={10})
    assert summary.state == "none"


def test_criterion_linked_beats_the_recorded_outcome():
    # _apply_criterion_linked_completion runs last in the summarizer and wins;
    # the card must follow the same precedence.
    ex = _exercise(
        hidden_tests="assert True",
        completion_criterion_uids_json=json.dumps(["a", "b"]),
    )
    events = [_event(criterion_id=10, status="partial", outcome="completed")]
    summary = completion_summary(ex, events, selected_criterion_ids={10, 11})
    assert summary.state == "partial"


def test_unresolvable_criterion_uids_fall_back_to_the_kind_signal():
    # Ticked uids that no longer resolve to criteria mean the summarizer's
    # criterion path no-ops too, so the kind-based verdict is what was persisted.
    ex = _exercise(
        hidden_tests="assert True",
        completion_criterion_uids_json=json.dumps(["gone"]),
    )
    summary = completion_summary(
        ex, [_event(outcome="completed")], selected_criterion_ids=set()
    )
    assert summary.state == "met"


# ---------------------------------------------------------------------------
# per-kind deterministic signals (binary: none / met)
# ---------------------------------------------------------------------------


def test_hidden_tests_exercise_uses_the_recorded_outcome():
    ex = _exercise(hidden_tests="assert True")
    assert completion_summary(
        ex, [_event(outcome="completed")], selected_criterion_ids=set()
    ).state == "met"
    assert completion_summary(
        ex, [_event(outcome="in_progress")], selected_criterion_ids=set()
    ).state == "none"


def test_assessed_exercise_with_no_evidence_yet_is_none():
    ex = _exercise(hidden_tests="assert True")
    summary = completion_summary(ex, [], selected_criterion_ids=set())
    assert summary.state == "none"


def test_latest_outcome_wins_over_an_earlier_one():
    ex = _exercise(hidden_tests="assert True")
    events = [
        _event(outcome="completed", event_id=1, created_at="2026-01-01T00:00:00+00:00"),
        _event(outcome="in_progress", event_id=2, created_at="2026-01-02T00:00:00+00:00"),
    ]
    assert completion_summary(ex, events, selected_criterion_ids=set()).state == "none"


def test_ta_office_hours_with_topics_is_assessed():
    ex = _exercise(kind="ta_office_hours", ta_topics_json=json.dumps([{"uid": "t1"}]))
    summary = completion_summary(
        ex, [_event(outcome="completed")], selected_criterion_ids=set()
    )
    assert summary.state == "met"


def test_ta_office_hours_without_topics_is_not_applicable():
    ex = _exercise(kind="ta_office_hours", ta_topics_json="[]")
    summary = completion_summary(
        ex, [_event(outcome="completed")], selected_criterion_ids=set()
    )
    assert summary.state == "not_applicable"


def test_predict_run_with_items_is_assessed():
    ex = _exercise(
        kind="predict_run",
        prediction_items_json=json.dumps([{"item_uid": "i1"}]),
    )
    summary = completion_summary(
        ex, [_event(outcome="completed")], selected_criterion_ids=set()
    )
    assert summary.state == "met"


def test_broken_code_without_hidden_tests_is_not_applicable():
    ex = _exercise(kind="broken_code")
    summary = completion_summary(
        ex, [_event(outcome="completed")], selected_criterion_ids=set()
    )
    assert summary.state == "not_applicable"


def test_malformed_source_json_is_tolerated():
    ex = _exercise(hidden_tests="assert True")
    event = _event()
    object.__setattr__(event, "source_json", "not-a-dict")
    assert completion_summary(ex, [event], selected_criterion_ids=set()).state == "none"
