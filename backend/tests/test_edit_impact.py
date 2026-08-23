"""Tests for `exercise.edit_impact` — what a manager's edit does to live sessions.

The classifier answers one question: if a student is mid-session when this save
lands, does the session stay coherent? It is what decides whether the save
offers to keep sessions or recommends a reset, and what the changelog entry is
seeded with.
"""

from __future__ import annotations

import json

from mira.exercise.edit_impact import classify_edit
from mira.storage.exercise_repository import Exercise


def _ex(kind: str = "pair_coding", **overrides) -> Exercise:
    base = dict(
        id=1,
        kind=kind,
        title="T",
        description="A description",
        manager_prompt=None,
        topics=None,
        created_at="t",
        updated_at="t",
    )
    base.update(overrides)
    return Exercise(**base)


def _topic(uid: str, question: str, answers: list[str] | None = None) -> dict:
    return {
        "uid": uid,
        "question": question,
        "objective_references": [],
        "expected_answers": answers or ["An answer."],
    }


# ---------------------------------------------------------------------------
# No-op saves
# ---------------------------------------------------------------------------


def test_unchanged_fields_are_not_counted():
    """The form submits every field on every save, so only real changes count."""
    ex = _ex(title="T", description="A description")
    impact = classify_edit(ex, {"title": "T", "description": "A description"})
    assert impact.severity == "silent"
    assert impact.fields == []


def test_empty_submission_is_silent():
    assert classify_edit(_ex(), {}).severity == "silent"


# ---------------------------------------------------------------------------
# Severity per field
# ---------------------------------------------------------------------------


def test_description_edit_is_cosmetic():
    impact = classify_edit(_ex(), {"description": "A better description"})
    assert impact.severity == "cosmetic"
    assert [f.field for f in impact.fields] == ["description"]


def test_title_edit_is_cosmetic():
    assert classify_edit(_ex(), {"title": "New title"}).severity == "cosmetic"


def test_reference_solution_edit_is_silent():
    """Manager-only: it reaches neither the student nor any persona."""
    impact = classify_edit(_ex(), {"reference_solution": "print(1)"})
    assert impact.severity == "silent"


def test_manager_prompt_edit_is_divergent():
    impact = classify_edit(_ex(), {"manager_prompt": "Be terse"})
    assert impact.severity == "divergent"


def test_completion_criteria_edit_is_divergent():
    impact = classify_edit(_ex(), {"completion_criterion_uids_json": '["c1"]'})
    assert impact.severity == "divergent"


def test_raising_a_resource_limit_is_silent():
    ex = _ex(run_mem_limit_mb=256)
    assert classify_edit(ex, {"run_mem_limit_mb": 512}).severity == "silent"


def test_lowering_a_resource_limit_is_divergent():
    ex = _ex(run_mem_limit_mb=512)
    impact = classify_edit(ex, {"run_mem_limit_mb": 256})
    assert impact.severity == "divergent"


def test_before_script_edit_is_breaking_for_a_code_kind():
    impact = classify_edit(_ex("pair_coding"), {"before_script": "echo hi"})
    assert impact.severity == "breaking"


def test_before_script_edit_is_silent_for_office_hours():
    """TA office hours runs no code, so its sandbox cannot break a session."""
    impact = classify_edit(_ex("ta_office_hours"), {"before_script": "echo hi"})
    assert impact.severity == "silent"


def test_starter_code_edit_is_breaking_for_broken_code():
    """The buggy program *is* the thing the whole transcript refers to."""
    ex = _ex("broken_code", starter_code="x = 1")
    impact = classify_edit(ex, {"starter_code": "x = 2"})
    assert impact.severity == "breaking"


def test_starter_code_edit_is_divergent_for_pair_coding():
    ex = _ex("pair_coding", starter_code="x = 1")
    assert classify_edit(ex, {"starter_code": "x = 2"}).severity == "divergent"


def test_mode_change_is_breaking():
    ex = _ex("pair_coding", mode="driver")
    assert classify_edit(ex, {"mode": "navigator"}).severity == "breaking"


# ---------------------------------------------------------------------------
# ai_assisted_dev
# ---------------------------------------------------------------------------


def test_invocation_contract_edit_is_breaking():
    ex = _ex("ai_assisted_dev", invocation_contract="tool --in FILE")
    impact = classify_edit(ex, {"invocation_contract": "renamed --in FILE"})
    assert impact.severity == "breaking"


def test_decision_points_edit_is_breaking():
    ex = _ex("ai_assisted_dev", decision_points_json='[{"point_uid": "a", "text": "x"}]')
    impact = classify_edit(ex, {"decision_points_json": '[{"point_uid": "a", "text": "y"}]'})
    assert impact.severity == "breaking"


def test_hidden_checks_edit_is_divergent_and_concealed():
    ex = _ex("ai_assisted_dev", hidden_checks_json='[{"check_uid": "a", "label": "x", "code": "c"}]')
    impact = classify_edit(
        ex, {"hidden_checks_json": '[{"check_uid": "a", "label": "x", "code": "d"}]'}
    )
    assert impact.severity == "divergent"
    assert impact.conceals_content is True


def test_raising_the_submission_limit_is_silent():
    ex = _ex("ai_assisted_dev", submission_limit=3)
    assert classify_edit(ex, {"submission_limit": 5}).severity == "silent"


def test_lowering_the_submission_limit_is_breaking():
    ex = _ex("ai_assisted_dev", submission_limit=5)
    assert classify_edit(ex, {"submission_limit": 2}).severity == "breaking"


# ---------------------------------------------------------------------------
# predict_run — per-item, by uid
# ---------------------------------------------------------------------------


def _items(*specs: tuple[str, str]) -> str:
    return json.dumps(
        [{"item_uid": uid, "language": "python", "code": code, "question": "?"} for uid, code in specs]
    )


def test_appending_a_prediction_item_is_cosmetic():
    ex = _ex("predict_run", prediction_items_json=_items(("a", "1")))
    impact = classify_edit(ex, {"prediction_items_json": _items(("a", "1"), ("b", "2"))})
    assert impact.severity == "cosmetic"


def test_reordering_prediction_items_is_silent():
    ex = _ex("predict_run", prediction_items_json=_items(("a", "1"), ("b", "2")))
    impact = classify_edit(ex, {"prediction_items_json": _items(("b", "2"), ("a", "1"))})
    assert impact.severity == "silent"


def test_editing_an_existing_prediction_item_is_breaking():
    ex = _ex("predict_run", prediction_items_json=_items(("a", "1")))
    impact = classify_edit(ex, {"prediction_items_json": _items(("a", "changed"))})
    assert impact.severity == "breaking"


def test_removing_a_prediction_item_is_breaking():
    ex = _ex("predict_run", prediction_items_json=_items(("a", "1"), ("b", "2")))
    impact = classify_edit(ex, {"prediction_items_json": _items(("a", "1"))})
    assert impact.severity == "breaking"


# ---------------------------------------------------------------------------
# ta_office_hours — scoped to the topic that actually changed
# ---------------------------------------------------------------------------


def test_editing_one_topic_scopes_the_impact_to_that_topic():
    ex = _ex(
        "ta_office_hours",
        ta_topics_json=json.dumps([_topic("lists", "Q1"), _topic("tuples", "Q2")]),
    )
    impact = classify_edit(
        ex,
        {"ta_topics_json": json.dumps([_topic("lists", "Q1"), _topic("tuples", "Q2 rewritten")])},
    )
    assert impact.severity == "divergent"
    assert impact.topic_uids == ["tuples"]
    assert impact.exercise_scoped is False


def test_reordering_topics_is_silent():
    a, b = _topic("lists", "Q1"), _topic("tuples", "Q2")
    ex = _ex("ta_office_hours", ta_topics_json=json.dumps([a, b]))
    impact = classify_edit(ex, {"ta_topics_json": json.dumps([b, a])})
    assert impact.severity == "silent"
    assert impact.topic_uids == []


def test_removing_a_topic_is_breaking_and_scoped_to_it():
    a, b = _topic("lists", "Q1"), _topic("tuples", "Q2")
    ex = _ex("ta_office_hours", ta_topics_json=json.dumps([a, b]))
    impact = classify_edit(ex, {"ta_topics_json": json.dumps([a])})
    assert impact.severity == "breaking"
    assert impact.topic_uids == ["tuples"]


def test_adding_a_topic_is_cosmetic_and_scoped_to_nothing():
    """Nobody can have a session in a topic that did not exist."""
    a = _topic("lists", "Q1")
    ex = _ex("ta_office_hours", ta_topics_json=json.dumps([a]))
    impact = classify_edit(ex, {"ta_topics_json": json.dumps([a, _topic("new", "Q")])})
    assert impact.severity == "cosmetic"
    assert impact.topic_uids == []


def test_editing_expected_answers_is_concealed():
    ex = _ex("ta_office_hours", ta_topics_json=json.dumps([_topic("lists", "Q1", ["old"])]))
    impact = classify_edit(
        ex, {"ta_topics_json": json.dumps([_topic("lists", "Q1", ["new"])])}
    )
    assert impact.conceals_content is True
    assert impact.topic_uids == ["lists"]


def test_manager_prompt_on_a_ta_exercise_is_exercise_scoped():
    ex = _ex("ta_office_hours", ta_topics_json=json.dumps([_topic("lists", "Q1")]))
    impact = classify_edit(ex, {"manager_prompt": "Be terse"})
    assert impact.exercise_scoped is True
    assert impact.topic_uids == []


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def test_severity_is_the_worst_of_the_changed_fields():
    ex = _ex("broken_code", starter_code="x = 1", description="A description")
    impact = classify_edit(
        ex, {"description": "New", "starter_code": "x = 2"}
    )
    assert impact.severity == "breaking"
    assert {f.field for f in impact.fields} == {"description", "starter_code"}


def test_fields_are_ordered_worst_first():
    ex = _ex("broken_code", starter_code="x = 1", description="A description")
    impact = classify_edit(ex, {"description": "New", "starter_code": "x = 2"})
    assert impact.fields[0].field == "starter_code"


def test_every_impact_names_the_field_for_the_manager():
    ex = _ex("broken_code", starter_code="x = 1")
    impact = classify_edit(ex, {"starter_code": "x = 2"})
    assert impact.fields[0].label
    assert impact.fields[0].reason
