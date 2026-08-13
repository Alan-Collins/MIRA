"""Unit tests for the advisory mastery-criterion linter.

The linter is heuristic and non-blocking: it flags criterion text likely to grade
unreliably (internal-state verbs, compound criteria, verb-field/label mismatches,
paraphrases of the objective, empty labels). See docs/authoring/authoring-learning-objectives.md.
"""

from mira.course.criterion_lint import lint_criteria, lint_criterion, lint_objective


def _codes(
    label: str, objective_label: str | None = None, verb: str | None = None
) -> set[str]:
    return {w["code"] for w in lint_criterion(label, objective_label, verb)}


def test_clean_criterion_has_no_warnings() -> None:
    assert lint_criterion(
        "Student predicts that `t[0] = 1` on a tuple raises TypeError.",
        "Choose tuples vs lists appropriately",
        "predicts_traces",
    ) == []


def test_clean_writes_criterion_has_no_warnings() -> None:
    assert lint_criterion(
        "Student writes a tuple literal such as `p = (3, 4)`.", verb="writes_implements"
    ) == []


def test_internal_state_verb_is_flagged() -> None:
    assert "internal_state_verb" in _codes("Student understands tuples.")


def test_internal_state_verb_after_auxiliary_is_flagged() -> None:
    # "is aware of" — the verb is not the first token.
    assert "internal_state_verb" in _codes("Student is aware of tuple immutability.")


def test_literal_verb_but_label_reads_like_vocabulary_verb_is_flagged() -> None:
    # verb=literal but the label leads with a vocabulary verb ("lists" → identifies_locates).
    codes = _codes("Student lists the directories in the current PATH.", verb="literal")
    assert "verb_label_mismatch" in codes
    assert "internal_state_verb" not in codes


def test_matching_verb_field_does_not_flag_mismatch() -> None:
    # Same label, but the author correctly picked the class → no mismatch warning.
    codes = _codes(
        "Student lists the directories in the current PATH.", verb="identifies_locates"
    )
    assert "verb_label_mismatch" not in codes


def test_vocabulary_verb_conflicting_with_the_label_is_flagged() -> None:
    # The label was rewritten to lead with "predicts" but the verb still says
    # states_defines: the grader would demand a pre-reveal prediction of a criterion
    # the author means as recall. Both classes are named so the author can pick.
    warnings = lint_criterion(
        "Student predicts the output of the loop before running it.",
        verb="states_defines",
    )
    conflict = next(w for w in warnings if w["code"] == "verb_label_conflict")
    assert "states_defines" in conflict["message"]
    assert "predicts_traces" in conflict["message"]


def test_conflicting_verb_does_not_also_raise_the_literal_mismatch() -> None:
    codes = _codes(
        "Student predicts the output of the loop before running it.",
        verb="states_defines",
    )
    assert "verb_label_mismatch" not in codes
    assert "literal_no_bar" not in codes


def test_vocabulary_verb_with_no_inferrable_lead_is_not_flagged() -> None:
    # Inference is conservative: a label that leads with no recognised verb says
    # nothing about the author's intent, so a real verb class stands unchallenged.
    assert _codes(
        "Termination of the recursive call is stated.", verb="states_defines"
    ) == set()


def test_internal_state_verb_takes_precedence_over_the_conflict_warning() -> None:
    codes = _codes("Student understands why the loop terminates.", verb="writes_implements")
    assert codes == {"internal_state_verb"}


def test_literal_verb_with_no_concrete_bar_is_flagged() -> None:
    # verb=literal, no vocabulary lead and no concrete bar → the label carries no bar.
    codes = _codes("Student grapples with recursion thoroughly.", verb="literal")
    assert "literal_no_bar" in codes


def test_controlled_verb_after_auxiliary_is_accepted() -> None:
    assert _codes(
        "Student can predict the output of the loop before running it.",
        verb="predicts_traces",
    ) == set()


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
        {"label": "Student writes a tuple literal such as `p = (3, 4)`.", "verb": "writes_implements"},
        {"label": "Student understands tuples.", "verb": "literal"},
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


def test_catalog_many_artifacts_under_one_verb_is_flagged() -> None:
    # One verb ("writes") gated against five separate artifacts — an un-masterable list.
    codes = _codes(
        "Student writes a string literal, an integer literal, a float literal, "
        "a list literal, and a dict literal using correct Python syntax."
    )
    assert "catalog" in codes


def test_catalog_each_construction_is_flagged() -> None:
    codes = _codes(
        "Student states at least two key properties of each class "
        "(e.g., str is ordered and immutable; list is ordered and mutable)."
    )
    assert "catalog" in codes


def test_parenthetical_example_list_is_not_catalog() -> None:
    # Comma-separated items inside an e.g. clause are examples, not a catalog gate.
    codes = _codes(
        "Student writes a compound condition using and and or with parenthetical "
        "grouping to control precedence, e.g., pid == 100 and (a == b or a == c)."
    )
    assert "catalog" not in codes


def test_clean_criterion_is_not_catalog() -> None:
    assert "catalog" not in _codes(
        "Student predicts that `t[0] = 1` on a tuple raises TypeError."
    )


def test_each_in_iteration_or_trace_context_is_not_catalog() -> None:
    # "each method call" / "each nested list" describe iteration, not an enumerated set.
    assert "catalog" not in _codes(
        "Student traces `x.strip().split()` step by step, stating the return type "
        "after each method call."
    )
    assert "catalog" not in _codes(
        "Student writes a for loop that unpacks each nested list into named variables."
    )


def test_clausal_commas_are_not_catalog() -> None:
    # Commas introducing subordinate clauses ("after ...", "because ...") are not a list.
    assert "catalog" not in _codes(
        "Student predicts that code after the loop body executes only once, after all "
        "iterations are complete, because it is not indented."
    )
    assert "catalog" not in _codes(
        "Student predicts that an empty list or zero evaluates as falsy, causing a while "
        "condition to become False, and that a non-empty value is truthy."
    )


def test_objective_with_too_many_criteria_is_flagged() -> None:
    criteria = [{"label": f"Student writes example number {i}."} for i in range(6)]
    codes = {w["code"] for w in lint_objective("Big objective", criteria)}
    assert "too_many_criteria" in codes


def test_objective_within_criteria_budget_is_clean() -> None:
    criteria = [{"label": f"Student writes example number {i}."} for i in range(4)]
    assert lint_objective("Fine objective", criteria) == []
