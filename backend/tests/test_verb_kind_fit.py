"""Unit tests for the shared verb x exercise-kind/mode fit rules."""

from __future__ import annotations

from mira.course.verb_kind_fit import evaluate_verb_kind_fit


def _codes(kind, mode, verbs):
    return [(i.severity, i.code) for i in evaluate_verb_kind_fit(kind, mode, verbs)]


def test_navigator_writes_is_blocking() -> None:
    issues = evaluate_verb_kind_fit("pair_coding", "navigator", {"writes_implements"})
    assert [i.severity for i in issues] == ["blocking"]
    assert "navigator" in issues[0].message


def test_driver_writes_is_fine() -> None:
    assert evaluate_verb_kind_fit("pair_coding", "driver", {"writes_implements"}) == []


def test_ta_office_hours_writes_and_debugs_blocking_single_issue() -> None:
    issues = evaluate_verb_kind_fit(
        "ta_office_hours", None, {"writes_implements", "debugs_corrects"}
    )
    assert [i.severity for i in issues] == ["blocking"]
    # Names sorted and both surfaced in one message (matches the old inline behavior).
    assert "debugs_corrects, writes_implements" in issues[0].message


def test_ta_office_hours_predicts_is_advisory() -> None:
    assert _codes("ta_office_hours", None, {"predicts_traces"}) == [
        ("advisory", "talk_only_predicts")
    ]


def test_ta_office_hours_writes_and_predicts_yields_block_then_advisory() -> None:
    severities = [
        i.severity
        for i in evaluate_verb_kind_fit(
            "ta_office_hours", None, {"writes_implements", "predicts_traces"}
        )
    ]
    assert severities == ["blocking", "advisory"]


def test_benign_verbs_produce_no_issues() -> None:
    assert evaluate_verb_kind_fit("pair_coding", "driver", {"states_defines"}) == []
    assert evaluate_verb_kind_fit("ta_office_hours", None, {"explains_justifies"}) == []


def test_mentor_validate_verb_fit_composes_identical_strings() -> None:
    """Regression: the mentor tool's (error, warning) strings are unchanged by the
    refactor to call ``evaluate_verb_kind_fit`` (backend blocking rules win)."""
    nav = evaluate_verb_kind_fit("pair_coding", "navigator", {"writes_implements"})[0]
    assert f"Error: {nav.message}" == (
        "Error: this exercise targets a writes/implements criterion, but a "
        "navigator-mode pair exercise has the AI write the code — the student "
        "authors nothing, so that criterion can never reach mastery. Use driver "
        "mode, or target it with a different exercise."
    )

    predict = evaluate_verb_kind_fit("ta_office_hours", None, {"predicts_traces"})[0]
    assert f"Note: {predict.message}" == (
        "Note: this exercise targets a predicts/traces criterion in a "
        "talk-only TA office-hours session. That can work, but make sure the "
        "student commits a prediction before the answer is revealed, or the "
        "criterion will cap at partial."
    )
