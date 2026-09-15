"""What a manager's edit does to a student session that is already running.

Editing a live exercise used to archive every active session unconditionally,
which made a typo fix cost every student their work. It does not any more — but
"keep the sessions" is only safe for *some* edits, so something has to say which.
That is this module.

The classification is per ``(kind, field)`` and is deliberately conservative in
one direction only: a field nobody has classified counts as ``divergent``, never
as silent. An unnoticed breakage is worth more than an unnecessary warning.

Four severities, worst last:

- ``silent`` — no student-visible effect on a running session.
- ``cosmetic`` — visible, but the transcript stays coherent.
- ``divergent`` — the session keeps working, but earlier turns or earlier
  verdicts no longer agree with the exercise. Worth a changelog note; a reset is
  the student's call, not a requirement.
- ``breaking`` — the session is left inconsistent or unusable. A reset is the
  honest outcome.

Two fields also carry scope, both used by the changelog:

- ``topic_uids`` — TA office hours only. An edit to one topic must not badge the
  others: none of them changed, and saying so would assert something false.
- ``conceals_content`` — the edit touched something the student is never shown
  (an answer key, a hidden check). The manager's student-visible note defaults
  to empty for these, because the field they most want to describe is the one
  they most must not quote.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field as dataclass_field
from typing import Literal

from ..storage.exercise_repository import Exercise

Severity = Literal["silent", "cosmetic", "divergent", "breaking"]

_ORDER: dict[str, int] = {"silent": 0, "cosmetic": 1, "divergent": 2, "breaking": 3}

# A field absent from every table below. Never silent — see the module docstring.
_UNCLASSIFIED: Severity = "divergent"


@dataclass(frozen=True)
class FieldImpact:
    """One changed field and what it does to a running session."""

    field: str
    label: str
    severity: Severity
    reason: str
    # TA office hours: the topic this impact belongs to, or None for an edit
    # that applies to the whole exercise.
    topic_uid: str | None = None
    # The edit touched content withheld from the student (answer key, hidden
    # check, reference solution).
    concealed: bool = False


@dataclass(frozen=True)
class EditImpact:
    severity: Severity
    fields: list[FieldImpact] = dataclass_field(default_factory=list)
    topic_uids: list[str] = dataclass_field(default_factory=list)
    exercise_scoped: bool = False
    conceals_content: bool = False


# ---------------------------------------------------------------------------
# The tables
# ---------------------------------------------------------------------------

# (severity, manager-facing label, why it matters to a running session)
_Spec = tuple[Severity, str, str]

_COMMON: dict[str, _Spec] = {
    "title": ("cosmetic", "Title", "The card and top bar rename; the session is unaffected."),
    "description": (
        "cosmetic",
        "Description",
        "Students see the new brief. A substantive rewrite may not match answers "
        "the AI already gave.",
    ),
    "manager_prompt": (
        "divergent",
        "AI guidance",
        "The persona behaves differently from the next turn on; earlier turns do not.",
    ),
    "allow_student_reset": (
        "cosmetic",
        "Student reset",
        "Enables or disables the restart control the next time the view loads.",
    ),
    "slug": ("silent", "Slug", "Not read during a session."),
    "module_id": ("silent", "Module", "Regroups the card; the session is unaffected."),
    "persona_names": ("silent", "Persona names", "Derived from the topics."),
    "exercise_uid": ("silent", "Internal id", "Not read during a session."),
    "is_test_draft": ("silent", "Draft flag", "Internal."),
    "test_draft_source_id": ("silent", "Draft source", "Internal."),
    "reference_solution": (
        "silent",
        "Reference solution",
        "Manager-only — it reaches neither the student nor any persona.",
    ),
    "course_run_id": (
        "divergent",
        "Course run",
        "Objectives and criteria are re-resolved; evidence already recorded may stop counting.",
    ),
    "status": (
        "divergent",
        "Publication status",
        "A running session continues, but the exercise may no longer be reachable "
        "once the student leaves it.",
    ),
    "available_from": (
        "divergent",
        "Available from",
        "A running session continues, but the exercise may no longer be reachable "
        "once the student leaves it.",
    ),
    "available_until": (
        "divergent",
        "Available until",
        "A running session continues, but the exercise may no longer be reachable "
        "once the student leaves it.",
    ),
    "archived_at": (
        "divergent",
        "Archive date",
        "A running session continues, but the exercise may no longer be reachable "
        "once the student leaves it.",
    ),
    "objective_ids_json": (
        "divergent",
        "Targeted objectives",
        "Past work is re-scored: evidence filed under a criterion no longer targeted "
        "stops counting.",
    ),
    "objective_criteria_uids_json": (
        "divergent",
        "Targeted criteria",
        "Past work is re-scored: evidence filed under a criterion no longer targeted "
        "stops counting.",
    ),
    "evidence_scope_json": (
        "divergent",
        "Evidence scope",
        "Sessions summarised from now on are scored against the new scope; evidence "
        "already recorded stands.",
    ),
    "completion_criterion_uids_json": (
        "divergent",
        "Completion criteria",
        "Past work is re-scored — a student who had completed this may no longer have, "
        "or may now have.",
    ),
    "completion_criteria": (
        "divergent",
        "Completion criteria",
        "Past work is re-scored against the new wording.",
    ),
    "topics": ("divergent", "Topics", "The persona's brief changes from the next turn on."),
    "runner_image_id": (
        "divergent",
        "Runner image",
        "Code that ran a moment ago may behave differently in the new image.",
    ),
    "before_script": (
        "breaking",
        "Sandbox setup script",
        "The sandbox is rebuilt on the next run; student code that depends on the "
        "old files stops working.",
    ),
    "starter_code_language": (
        "breaking",
        "Starter code language",
        "The student's existing code would be run through a different interpreter.",
    ),
}

_BY_KIND: dict[str, dict[str, _Spec]] = {
    "pair_coding": {
        "focus": ("cosmetic", "Coaching focus", "Changes how much the coach volunteers."),
        "mode": ("breaking", "Mode", "Driver and navigator are different views and different sessions."),
        "hidden_tests": (
            "divergent",
            "Hidden tests",
            "Read live when the student submits; a verdict already earned is not re-run.",
        ),
        "starter_code": (
            "divergent",
            "Starter code",
            "The student's editor already holds their own version.",
        ),
    },
    "broken_code": {
        "focus": ("cosmetic", "Coaching focus", "Changes how much the coach volunteers."),
        "hidden_tests": (
            "divergent",
            "Hidden tests",
            "Read live when the student submits; a verdict already earned is not re-run.",
        ),
        "starter_code": (
            "breaking",
            "Buggy program",
            "This is the program the whole conversation is about — every line the "
            "coach referred to moves.",
        ),
    },
    "ai_assisted_dev": {
        "invocation_contract": (
            "breaking",
            "Invocation contract",
            "It names the tool and how it is installed; every probe the student has "
            "run is invalidated.",
        ),
        "decision_points_json": (
            "breaking",
            "Decision points",
            "The tool the AI already built no longer matches the brief it was given.",
        ),
        "hidden_checks_json": (
            "divergent",
            "Completion checks",
            "The student has already spent submissions against the old checks.",
        ),
    },
    "ta_office_hours": {
        # TA office hours runs no code, so its sandbox fields cannot break a
        # session the way they do in a coding kind.
        "before_script": ("silent", "Sandbox setup script", "TA office hours runs no code."),
        "runner_image_id": ("silent", "Runner image", "TA office hours runs no code."),
        "starter_code_language": ("silent", "Language", "TA office hours runs no code."),
    },
}

# Fields whose content is deliberately withheld from the student.
_CONCEALED = {
    "hidden_checks_json",
    "decision_points_json",
    "hidden_tests",
    "reference_solution",
}


def _spec(kind: str, name: str) -> _Spec:
    by_kind = _BY_KIND.get(kind, {})
    if name in by_kind:
        return by_kind[name]
    if name in _COMMON:
        return _COMMON[name]
    return (_UNCLASSIFIED, name.replace("_", " ").capitalize(), "Changed.")


# ---------------------------------------------------------------------------
# Per-field special cases
# ---------------------------------------------------------------------------


def _decode_list(raw: str | None) -> list[dict]:
    try:
        value = json.loads(raw or "[]")
    except (json.JSONDecodeError, TypeError):
        return []
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _limit_impact(name: str, label: str, before, after) -> FieldImpact | None:
    """A raised cap can only help a running session; a lowered one can end it."""
    if before is not None and after is not None and after >= before:
        return None
    return FieldImpact(
        field=name,
        label=label,
        severity="divergent",
        reason=(
            f"{label} was lowered — code that ran a moment ago may now be killed "
            "mid-run."
        ),
    )


def _submission_limit_impact(before, after) -> FieldImpact | None:
    if before is not None and after is not None and (after >= before or after == 0):
        return None
    return FieldImpact(
        field="submission_limit",
        label="Submission budget",
        severity="breaking",
        reason=(
            "Lowering the budget can leave a student who has already spent "
            "submissions with none, mid-session."
        ),
    )


def _prediction_items_impact(before_raw: str | None, after_raw: str | None) -> FieldImpact | None:
    """Per-item, by uid.

    Order is not meaningful to a running session (the view resolves the current
    snippet by uid), but the *content* of an item the student may already be on
    is: it can put them on a snippet that no longer exists.
    """
    before = {str(i.get("item_uid", "")): i for i in _decode_list(before_raw)}
    after = {str(i.get("item_uid", "")): i for i in _decode_list(after_raw)}
    removed = set(before) - set(after)
    changed = {
        uid
        for uid in set(before) & set(after)
        if _item_body(before[uid]) != _item_body(after[uid])
    }
    added = set(after) - set(before)
    if removed or changed:
        return FieldImpact(
            field="prediction_items_json",
            label="Snippets",
            severity="breaking",
            reason=(
                "A snippet a student is part-way through was changed or removed; "
                "their session cannot resume on it."
            ),
        )
    if added:
        return FieldImpact(
            field="prediction_items_json",
            label="Snippets",
            severity="cosmetic",
            reason="New snippets were added at the end; existing work is untouched.",
        )
    return None  # reorder only


def _item_body(item: dict) -> tuple:
    return (
        item.get("language"),
        item.get("code"),
        item.get("question"),
        item.get("before_script"),
    )


def _ta_topics_impacts(before_raw: str | None, after_raw: str | None) -> list[FieldImpact]:
    """One impact per *changed topic*, never one for the field as a whole.

    A badge on a topic the manager did not touch asserts something false, and TA
    edits are almost always topic-specific.
    """
    before = {str(t.get("uid", "")): t for t in _decode_list(before_raw)}
    after = {str(t.get("uid", "")): t for t in _decode_list(after_raw)}
    impacts: list[FieldImpact] = []

    for uid in before.keys() - after.keys():
        impacts.append(FieldImpact(
            field="ta_topics_json",
            label="Topic removed",
            severity="breaking",
            reason="This topic no longer exists; any session in it cannot continue.",
            topic_uid=uid,
        ))
    for uid in before.keys() & after.keys():
        was, now = before[uid], after[uid]
        question_changed = str(was.get("question") or "") != str(now.get("question") or "")
        answers_changed = was.get("expected_answers") != now.get("expected_answers")
        refs_changed = was.get("objective_references") != now.get("objective_references")
        if not (question_changed or answers_changed or refs_changed):
            continue
        impacts.append(FieldImpact(
            field="ta_topics_json",
            label="Topic changed",
            severity="divergent",
            reason=(
                "The question changed mid-conversation."
                if question_changed
                else "How this topic is marked complete changed; past work is re-scored."
            ),
            topic_uid=uid,
            # An expected-answers edit is the case the two-note split exists for:
            # the rubric is never shown to the student, in session or out.
            concealed=answers_changed,
        ))
    if after.keys() - before.keys():
        # Nobody can hold a session in a topic that did not exist, so this is
        # scoped to no topic at all.
        impacts.append(FieldImpact(
            field="ta_topics_json",
            label="Topic added",
            severity="cosmetic",
            reason="A new topic is available; existing sessions are untouched.",
        ))
    return impacts


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def classify_edit(existing: Exercise, fields: dict) -> EditImpact:
    """Classify a pending update against the exercise as it stands.

    ``fields`` is the storage-kwargs dict headed for ``ExerciseRepository.update``
    — i.e. after the route's ``*_json`` conversions — so what is classified is
    what will actually land. Fields whose value is unchanged are dropped: the
    authoring form submits everything on every save, and without that a
    one-character title fix would read as an edit to the whole exercise.
    """
    impacts: list[FieldImpact] = []
    kind = existing.kind

    for name, after in fields.items():
        before = getattr(existing, name, None)
        if before == after:
            continue

        if name in ("run_mem_limit_mb", "run_timeout_s"):
            label = "Memory limit" if name == "run_mem_limit_mb" else "Run timeout"
            impact = _limit_impact(name, label, before, after)
            if impact is not None:
                impacts.append(impact)
            continue

        if name == "submission_limit":
            impact = _submission_limit_impact(before, after)
            if impact is not None:
                impacts.append(impact)
            continue

        if name == "prediction_items_json":
            impact = _prediction_items_impact(before, after)
            if impact is not None:
                impacts.append(impact)
            continue

        if name == "ta_topics_json":
            impacts.extend(_ta_topics_impacts(before, after))
            continue

        severity, label, reason = _spec(kind, name)
        impacts.append(FieldImpact(
            field=name,
            label=label,
            severity=severity,
            reason=reason,
            concealed=name in _CONCEALED,
        ))

    # A silent classification is a real answer, but not one worth showing anyone:
    # drop it so the manager's list holds only what actually matters.
    reportable = [i for i in impacts if i.severity != "silent"]

    reportable.sort(key=lambda i: -_ORDER[i.severity])
    severity: Severity = "silent"
    for i in reportable:
        if _ORDER[i.severity] > _ORDER[severity]:
            severity = i.severity

    topic_uids: list[str] = []
    for i in reportable:
        if i.topic_uid and i.topic_uid not in topic_uids:
            topic_uids.append(i.topic_uid)

    return EditImpact(
        severity=severity,
        fields=reportable,
        topic_uids=topic_uids,
        exercise_scoped=any(i.topic_uid is None for i in reportable),
        conceals_content=any(i.concealed for i in reportable),
    )
