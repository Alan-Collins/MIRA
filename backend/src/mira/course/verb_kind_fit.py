"""Deterministic verb x exercise-kind/mode fit rules — single source of truth.

Some mastery-criterion verb classes cannot be demonstrated in some exercise shapes, so
the grader would permanently cap those criteria at ``partial``. These rules were
previously duplicated in ``orchestration/tools/mentor.py::_validate_verb_fit`` (blocking,
at exercise-creation time) and ``frontend/src/lib/verbFit.ts`` (advisory, in the manager
form). This module ports the backend rules so they live once; ``_validate_verb_fit`` calls
``evaluate_verb_kind_fit`` and the module-review ``verb_kind_fit`` check reuses the same
verdicts.

The messages here are the neutral bodies (no ``Error:`` / ``Note:`` prefix); callers that
need the mentor-tool phrasing prepend their own prefix, so this module stays presentation
neutral while the *rules* stay identical.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal

# Verbs requiring the student to author or fix code (a talk-only session can't show them).
_AUTHORING_VERBS = ("writes_implements", "debugs_corrects")


@dataclass(frozen=True)
class VerbKindFitIssue:
    """One verb/kind mismatch for an exercise.

    ``severity`` is ``blocking`` when the criterion can *never* reach mastery in this shape
    (the mentor tool refuses creation), or ``advisory`` when it merely risks capping at
    partial. ``code`` is a stable discriminator; ``verbs`` are the offending verb classes.
    """

    severity: Literal["blocking", "advisory"]
    code: str
    verbs: tuple[str, ...]
    message: str


def evaluate_verb_kind_fit(
    kind: str, mode: str | None, verbs: Iterable[str]
) -> list[VerbKindFitIssue]:
    """Return the verb/kind fit issues for an exercise of ``kind``/``mode`` targeting ``verbs``.

    ``verbs`` is the set of distinct criterion verb classes the exercise targets. An empty
    result means no misfit. Rules (the backend blocking rules are authoritative):

    - ``pair_coding`` navigator mode + ``writes_implements`` -> blocking (AI writes the code).
    - ``ta_office_hours`` + ``writes_implements``/``debugs_corrects`` -> blocking (talk-only).
    - ``ta_office_hours`` + ``predicts_traces`` -> advisory (only counts with a committed
      prediction).
    - ``predict_run`` + ``writes_implements``/``debugs_corrects`` -> blocking (read-only
      source; the view has no editor).
    - ``broken_code`` + ``writes_implements`` -> advisory (repair, not composition).

    Kinds not named here carry no rule, and that is not a claim of good fit: ``[]`` means
    "no known misfit". ``ai_assisted_dev`` is deliberately absent even for the authoring
    verbs — the student writes probe scripts, and directs the repair of a tool they cannot
    read, which is debugging in substance if not in keystrokes.
    """
    present = set(verbs)
    issues: list[VerbKindFitIssue] = []

    if kind == "pair_coding" and mode == "navigator" and "writes_implements" in present:
        issues.append(
            VerbKindFitIssue(
                severity="blocking",
                code="navigator_writes",
                verbs=("writes_implements",),
                message=(
                    "this exercise targets a writes/implements criterion, but a "
                    "navigator-mode pair exercise has the AI write the code — the student "
                    "authors nothing, so that criterion can never reach mastery. Use driver "
                    "mode, or target it with a different exercise."
                ),
            )
        )

    # Predict-and-run renders the snippet through a read-only ``SourceView`` — there is
    # no editor in the view at all — so the authoring verbs are unreachable for exactly
    # the reason they are in a talk-only session.
    if kind == "predict_run":
        blocking = present.intersection(_AUTHORING_VERBS)
        if blocking:
            names = ", ".join(sorted(blocking))
            issues.append(
                VerbKindFitIssue(
                    severity="blocking",
                    code="read_only_authoring",
                    verbs=tuple(sorted(blocking)),
                    message=(
                        f"this exercise targets a {names} criterion, which requires the "
                        "student to author or fix code. A predict-and-run exercise shows "
                        "the snippet read-only, so that criterion can never reach mastery "
                        "here. Use a pair_coding or broken_code exercise for it."
                    ),
                )
            )

    # Advisory, not blocking: a broken-code student really does edit code, so the verb is
    # evidenced — but only ever as a repair to something already written. A criterion
    # asking for code composed from nothing will cap at partial.
    if kind == "broken_code" and "writes_implements" in present:
        issues.append(
            VerbKindFitIssue(
                severity="advisory",
                code="repair_only_writes",
                verbs=("writes_implements",),
                message=(
                    "this exercise targets a writes/implements criterion in a broken-code "
                    "session, where the student edits code that is already written. That "
                    "can work, but if the criterion asks for code composed from nothing it "
                    "will cap at partial — use a pair_coding exercise for it."
                ),
            )
        )

    if kind == "ta_office_hours":
        blocking = present.intersection(_AUTHORING_VERBS)
        if blocking:
            names = ", ".join(sorted(blocking))
            issues.append(
                VerbKindFitIssue(
                    severity="blocking",
                    code="talk_only_authoring",
                    verbs=tuple(sorted(blocking)),
                    message=(
                        f"this exercise targets a {names} criterion, which requires the "
                        "student to author or fix code. A TA office-hours session is talk-only, "
                        "so that criterion can never reach mastery here. Use a pair_coding or "
                        "broken_code exercise for it."
                    ),
                )
            )
        if "predicts_traces" in present:
            issues.append(
                VerbKindFitIssue(
                    severity="advisory",
                    code="talk_only_predicts",
                    verbs=("predicts_traces",),
                    message=(
                        "this exercise targets a predicts/traces criterion in a talk-only TA "
                        "office-hours session. That can work, but make sure the student commits "
                        "a prediction before the answer is revealed, or the criterion will cap "
                        "at partial."
                    ),
                )
            )

    return issues
