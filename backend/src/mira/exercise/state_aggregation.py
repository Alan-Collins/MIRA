"""Pure helpers for rolling per-topic/per-exercise state into a single student
status. Shared by the student exercise-list route and the dashboard stats service
so both agree on what "finished" means.

Two independent axes live here, and they must not be conflated:

- ``aggregate_state`` — the *student's own* progress claim, from their session
  activity and their explicit "I'm finished" / Set Status choices.
- ``completion_summary`` — the *assessed* verdict against the completion
  definition the manager configured, derived from the summarizer's evidence.

An exercise can be "Finished" on the first axis and unmet on the second (a
student who stops early), or the reverse (criteria met in a session they left
with "Still in progress"). The card shows both rather than picking a winner.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from ..learning.state_service import _status_rank
from ..storage.evidence_repository import LearningEvidenceEvent
from ..storage.exercise_repository import Exercise
from ..storage.user_exercise_state_repository import UserExerciseState


def topic_uids_from_exercise(exercise: Exercise) -> list[str]:
    """Ordered topic uids for a TA office-hours exercise; empty for other kinds."""
    if exercise.kind != "ta_office_hours":
        return []
    try:
        topics = json.loads(exercise.ta_topics_json or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(topics, list):
        return []
    uids: list[str] = []
    for topic in topics:
        if isinstance(topic, dict):
            uid = topic.get("uid")
            if isinstance(uid, str) and uid:
                uids.append(uid)
    return uids


def aggregate_state(exercise: Exercise, state_rows: list[UserExerciseState]) -> str:
    """Single student status for an exercise: 'not_started' | 'in_progress' | 'finished'.

    A manual parent status wins. For TA office hours, roll up per-topic states (all
    finished → finished; all not_started → not_started; else in_progress). Other
    kinds use the parent row's status.
    """
    parent = next((r for r in state_rows if r.topic_uid == ""), None)
    if parent is not None and parent.manual_status:
        return parent.manual_status
    if exercise.kind == "ta_office_hours":
        topic_uids = topic_uids_from_exercise(exercise)
        if not topic_uids:
            return "not_started"
        state_by_uid = {r.topic_uid: r.status for r in state_rows if r.topic_uid}
        statuses = [state_by_uid.get(uid, "not_started") for uid in topic_uids]
        if all(s == "not_started" for s in statuses):
            return "not_started"
        if all(s == "finished" for s in statuses):
            return "finished"
        return "in_progress"
    return parent.status if parent is not None else "not_started"


@dataclass(frozen=True)
class CompletionSummary:
    """Assessed completion for one (student, exercise).

    ``state`` is one of:

    - ``not_applicable`` — the exercise configures no completion definition the
      pipeline assesses deterministically, so there is nothing to report. The
      card renders this as an absent signal, never as "unmet".
    - ``none`` / ``partial`` / ``met`` — progress against that definition.

    ``met_count`` / ``total_count`` are meaningful only for criterion-linked
    exercises (the sole path that can yield ``partial``); both are 0 otherwise.
    """

    state: str
    met_count: int = 0
    total_count: int = 0


def _decode_json_list(raw: str | None) -> list:
    try:
        value = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    return value if isinstance(value, list) else []


def _has_kind_completion_definition(exercise: Exercise) -> bool:
    """True when a per-kind deterministic completion signal applies.

    Mirrors the summarizer's normalizers exactly — anything they no-op on has no
    assessed verdict, only the extractor's unanchored narrative, which must not
    reach the student as a result.
    """
    if exercise.kind in ("pair_coding", "broken_code"):
        return bool(exercise.hidden_tests)
    if exercise.kind == "predict_run":
        return bool(_decode_json_list(exercise.prediction_items_json))
    if exercise.kind == "ta_office_hours":
        return bool(topic_uids_from_exercise(exercise))
    return False


def _latest_outcome_status(events: list[LearningEvidenceEvent]) -> str | None:
    """The ``exercise_outcome.status`` of the most recent event carrying one."""
    latest: tuple[str, int, str] | None = None
    for event in events:
        source = event.source_json if isinstance(event.source_json, dict) else {}
        outcome = source.get("exercise_outcome")
        if not isinstance(outcome, dict):
            continue
        status = outcome.get("status")
        if not isinstance(status, str) or not status:
            continue
        key = (event.created_at, event.id, status)
        if latest is None or key[:2] > latest[:2]:
            latest = key
    return latest[2] if latest is not None else None


def completion_summary(
    exercise: Exercise,
    events: list[LearningEvidenceEvent],
    *,
    selected_criterion_ids: set[int],
) -> CompletionSummary:
    """Roll this student's evidence for one exercise into an assessed verdict.

    ``events`` are the learning-evidence events for this (user, exercise);
    ``selected_criterion_ids`` are the exercise's ticked completion criteria
    already resolved from uids to ids (empty when it has none, or when none of
    them still resolve).

    Precedence follows the summarizer: the criterion-linked rule runs last there
    and wins, so it is checked first here. Everything else reads back the
    ``exercise_outcome`` the pipeline persisted rather than recomputing it.
    """
    if selected_criterion_ids:
        partial_rank = _status_rank("partial")
        met = {
            event.criterion_id
            for event in events
            if event.criterion_id in selected_criterion_ids
            and _status_rank(event.status) >= partial_rank
        }
        total = len(selected_criterion_ids)
        if len(met) >= total:
            state = "met"
        elif met:
            state = "partial"
        else:
            state = "none"
        return CompletionSummary(state=state, met_count=len(met), total_count=total)

    if not _has_kind_completion_definition(exercise):
        return CompletionSummary(state="not_applicable")

    return CompletionSummary(
        state="met" if _latest_outcome_status(events) == "completed" else "none"
    )
