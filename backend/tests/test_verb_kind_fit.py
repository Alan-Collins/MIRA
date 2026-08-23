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


def test_predict_run_authoring_verbs_are_blocking() -> None:
    """Predict-and-run shows read-only source: the student has no editor at all, so an
    authoring verb is exactly as unreachable there as in a talk-only session."""
    issues = evaluate_verb_kind_fit(
        "predict_run", None, {"writes_implements", "debugs_corrects"}
    )
    assert [i.severity for i in issues] == ["blocking"]
    assert issues[0].code == "read_only_authoring"
    # Both named in the one message, as the talk-only rule does.
    assert "debugs_corrects, writes_implements" in issues[0].message


def test_predict_run_authoring_verbs_reported_singly() -> None:
    issues = evaluate_verb_kind_fit("predict_run", None, {"debugs_corrects"})
    assert [(i.severity, i.verbs) for i in issues] == [("blocking", ("debugs_corrects",))]


def test_predict_run_predicts_is_its_natural_verb() -> None:
    """The verb the kind exists for must never be flagged in it."""
    assert evaluate_verb_kind_fit("predict_run", None, {"predicts_traces"}) == []
    assert evaluate_verb_kind_fit("predict_run", None, {"interprets"}) == []


def test_broken_code_writes_is_advisory_not_blocking() -> None:
    """A broken-code student edits code that is already there. That is real authoring,
    so it is not ruled out — but it is repair rather than composition, so a
    writes/implements criterion asking for code written from nothing caps at partial."""
    issues = evaluate_verb_kind_fit("broken_code", None, {"writes_implements"})
    assert [(i.severity, i.code) for i in issues] == [("advisory", "repair_only_writes")]


def test_broken_code_debugs_is_its_natural_verb() -> None:
    assert evaluate_verb_kind_fit("broken_code", None, {"debugs_corrects"}) == []


def test_ai_assisted_dev_has_no_authoring_rule() -> None:
    """The student writes probe scripts and directs the repair of a tool they cannot
    see. Neither authoring verb is ruled out here (a deliberate authoring decision —
    see PROGRESS.md), so the kind carries no rule at all."""
    assert (
        evaluate_verb_kind_fit(
            "ai_assisted_dev", "cli", {"writes_implements", "debugs_corrects"}
        )
        == []
    )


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
