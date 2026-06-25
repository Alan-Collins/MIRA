"""Unit tests for the advisory mastery-criterion linter.

The linter is heuristic and non-blocking: it flags criterion text likely to grade
unreliably (internal-state verbs, compound criteria, missing controlled verb,
paraphrases of the objective, empty labels). See docs/authoring-learning-objectives.md.
"""

from mira.course.criterion_lint import lint_criteria, lint_criterion


def _codes(label: str, objective_label: str | None = None) -> set[str]:
    return {w["code"] for w in lint_criterion(label, objective_label)}


def test_clean_criterion_has_no_warnings() -> None:
    assert lint_criterion(
        "Student predicts that `t[0] = 1` on a tuple raises TypeError.",
        "Choose tuples vs lists appropriately",
    ) == []


def test_clean_writes_criterion_has_no_warnings() -> None:
    assert lint_criterion("Student writes a tuple literal such as `p = (3, 4)`.") == []


def test_internal_state_verb_is_flagged() -> None:
    assert "internal_state_verb" in _codes("Student understands tuples.")


def test_internal_state_verb_after_auxiliary_is_flagged() -> None:
    # "is aware of" — the verb is not the first token.
    assert "internal_state_verb" in _codes("Student is aware of tuple immutability.")


def test_unrecognized_leading_verb_is_flagged() -> None:
    codes = _codes("Student lists the directories in the current PATH.")
    assert "unrecognized_verb" in codes
    assert "internal_state_verb" not in codes


def test_controlled_verb_after_auxiliary_is_accepted() -> None:
    assert _codes("Student can predict the output of the loop before running it.") == set()


def test_compound_criterion_with_second_verb_is_flagged() -> None:
    assert "compound" in _codes("Student writes a loop and explains its termination.")


def test_compound_with_or_is_flagged() -> None:
    assert "compound" in _codes("Student predicts the output or traces the call stack.")


def test_and_joining_objects_is_not_compound() -> None:
    # "a list and a tuple" are objects of one verb, not two behaviors.
    assert "compound" not in _codes("Student distinguishes a list and a tuple.")


def test_paraphrase_of_objective_is_flagged() -> None:
    codes = _codes(
        "Student understands conditional expressions in Python.",
        "Conditional expressions in Python",
    )
    assert "paraphrase" in codes


def test_concrete_criterion_is_not_paraphrase() -> None:
    codes = _codes(
        "Student predicts that `t[0] = 1` raises TypeError.",
        "Tuple immutability",
    )
    assert "paraphrase" not in codes


def test_paraphrase_not_flagged_without_objective_label() -> None:
    assert "paraphrase" not in _codes("Student handles conditional expressions in Python.")


def test_empty_label_is_flagged_and_short_circuits() -> None:
    assert lint_criterion("   ") == [{"code": "empty", "message": "Criterion label is empty."}]


def test_lint_criteria_returns_parallel_list() -> None:
    criteria = [
        {"label": "Student writes a tuple literal such as `p = (3, 4)`."},
        {"label": "Student understands tuples."},
    ]
    result = lint_criteria(criteria, "Use tuples")
    assert len(result) == 2
    assert result[0] == []
    assert {w["code"] for w in result[1]} == {"internal_state_verb", "paraphrase"} or (
        "internal_state_verb" in {w["code"] for w in result[1]}
    )


def test_lint_criteria_tolerates_missing_label() -> None:
    assert lint_criteria([{"description": "x"}], "obj") == [
        [{"code": "empty", "message": "Criterion label is empty."}]
    ]
