"""Pure helpers for rolling per-topic/per-exercise state into a single student
status. Shared by the student exercise-list route and the dashboard stats service
so both agree on what "finished" means."""

from __future__ import annotations

import json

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
