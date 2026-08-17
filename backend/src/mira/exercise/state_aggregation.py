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

    - ``not_applicable`` — the exercise configures nothing the pipeline assesses
      deterministically, so there is nothing to report. The card renders this as
      an absent signal, never as "unmet".
    - ``none`` / ``partial`` / ``met`` — progress against that definition.

    ``met_count`` / ``total_count`` are populated wherever the definition has
    countable parts (criteria, or TA topics); both are 0 for the binary
    hidden-test and predict-run verdicts.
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


def _source(event: LearningEvidenceEvent) -> dict:
    return event.source_json if isinstance(event.source_json, dict) else {}


def _is_popup(event: LearningEvidenceEvent) -> bool:
    """Popup-mentor evidence rides along on the parent exercise but is not an
    attempt at it, so it must never be mistaken for the latest attempt."""
    return _source(event).get("assistance_context") == "mentor_popup"


def _recency(event: LearningEvidenceEvent) -> tuple[str, int]:
    return (event.created_at, event.id)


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
    if exercise.kind == "ai_assisted_dev":
        return bool(_decode_json_list(exercise.hidden_checks_json))
    if exercise.kind == "ta_office_hours":
        return bool(topic_uids_from_exercise(exercise))
    return False


def _latest_attempt_events(
    events: list[LearningEvidenceEvent],
) -> list[LearningEvidenceEvent]:
    """Events from the student's most recent attempt at the exercise.

    An attempt is one conversation. Leaving and returning resumes the same
    conv, so this is "the latest attempt", not "the latest visit"; only an
    explicit Restart Conversation (or an exercise version bump) starts a new one.
    """
    attempts = [event for event in events if not _is_popup(event)]
    if not attempts:
        return []
    latest_conv = max(attempts, key=_recency).conv_id
    return [event for event in attempts if event.conv_id == latest_conv]


def _count_met(
    events: list[LearningEvidenceEvent], criterion_ids: set[int]
) -> CompletionSummary:
    partial_rank = _status_rank("partial")
    met = {
        event.criterion_id
        for event in events
        if event.criterion_id in criterion_ids
        and _status_rank(event.status) >= partial_rank
    }
    total = len(criterion_ids)
    if len(met) >= total:
        state = "met"
    elif met:
        state = "partial"
    else:
        state = "none"
    return CompletionSummary(state=state, met_count=len(met), total_count=total)


def _ta_topic_rollup(
    exercise: Exercise, events: list[LearningEvidenceEvent]
) -> CompletionSummary:
    """Completion across an office-hours exercise's topics.

    Office-hours sessions are per topic, so no single session can complete a
    multi-topic exercise. Each topic contributes its own latest session's
    verdict, exactly as ``aggregate_state`` rolls up the student-side axis.
    """
    topic_uids = topic_uids_from_exercise(exercise)
    latest_by_topic: dict[str, tuple[tuple[str, int], str]] = {}
    for event in events:
        source = _source(event)
        uid = source.get("ta_topic_uid")
        status = source.get("ta_topic_status")
        if not isinstance(uid, str) or uid not in topic_uids:
            continue
        if not isinstance(status, str):
            continue
        key = _recency(event)
        current = latest_by_topic.get(uid)
        if current is None or key > current[0]:
            latest_by_topic[uid] = (key, status)
    met = sum(
        1 for uid in topic_uids
        if (entry := latest_by_topic.get(uid)) is not None and entry[1] == "complete"
    )
    total = len(topic_uids)
    if met >= total:
        state = "met"
    elif met:
        state = "partial"
    else:
        state = "none"
    return CompletionSummary(state=state, met_count=met, total_count=total)


def _latest_outcome_status(events: list[LearningEvidenceEvent]) -> str | None:
    """The ``exercise_outcome.status`` of the most recent event carrying one."""
    latest: tuple[tuple[str, int], str] | None = None
    for event in events:
        outcome = _source(event).get("exercise_outcome")
        if not isinstance(outcome, dict):
            continue
        status = outcome.get("status")
        if not isinstance(status, str) or not status:
            continue
        key = _recency(event)
        if latest is None or key > latest[0]:
            latest = (key, status)
    return latest[1] if latest is not None else None


def latest_outcome_status(events: list[LearningEvidenceEvent]) -> str | None:
    """Public alias of :func:`_latest_outcome_status`.

    The mentor's debrief pack reports the assessed verdict for one session and
    has no use for the rest of the roll-up, which needs criterion ids resolved.
    """
    return _latest_outcome_status(events)


def completion_summary(
    exercise: Exercise,
    events: list[LearningEvidenceEvent],
    *,
    selected_criterion_ids: set[int],
    targeted_criterion_ids: set[int],
) -> CompletionSummary:
    """Roll this student's evidence for one exercise into an assessed verdict.

    ``events`` are the learning-evidence events for this (user, exercise);
    ``selected_criterion_ids`` are the exercise's ticked completion criteria and
    ``targeted_criterion_ids`` every criterion its primary objectives target,
    both already resolved from uids to ids.

    Precedence follows the summarizer: the criterion-linked rule runs last there
    and wins, so it is checked first here, then the per-kind signal. The
    targeted-criteria roll-up is MIRA's own fallback for exercises that would
    otherwise report nothing at all — it never displaces a configured definition.

    ``ai_assisted_dev`` is exempt from the criterion-linked rule: its checks are
    the completion definition, and a tick would *replace* them rather than add to
    them. That trade is bad here specifically, because the student is never told
    which checks failed, so there is no dependable narrative for an extractor to
    judge — and the debrief's coverage gap is computed from the checks, which
    would then contradict the card. Authoring refuses to store ticks now; this
    keeps a row saved before that (or imported with a course package) from
    outranking them anyway.

    Everything except the TA roll-up is scoped to the latest attempt: completion
    means "did the whole thing in one sitting", matching what the pipeline now
    records.

    Popup-mentor evidence is dropped up front, for every path. Completion is a
    property of an exercise *attempt*, and a popup is a conversation held beside
    one — it never sees the attempt at all, so it has no standing to judge it in
    either direction. The pipeline no longer writes completion signals from a
    popup pass; this is the read-side half of the same rule, in one place rather
    than three (``_latest_attempt_events`` used to be the only path that had it).
    """
    events = [event for event in events if not _is_popup(event)]

    if selected_criterion_ids and exercise.kind != "ai_assisted_dev":
        return _count_met(_latest_attempt_events(events), selected_criterion_ids)

    if exercise.kind == "ta_office_hours" and topic_uids_from_exercise(exercise):
        return _ta_topic_rollup(exercise, events)

    if _has_kind_completion_definition(exercise):
        # Binary by nature (the tests passed or they didn't), and the pipeline
        # already scoped its verdict to one session — read it back rather than
        # recomputing from evidence that cannot express it.
        return CompletionSummary(
            state="met" if _latest_outcome_status(events) == "completed" else "none"
        )

    if targeted_criterion_ids:
        return _count_met(_latest_attempt_events(events), targeted_criterion_ids)

    return CompletionSummary(state="not_applicable")


def latest_attempt_conv_id(events: list[LearningEvidenceEvent]) -> str | None:
    """The conversation of the student's most recent attempt, or None.

    Lets a card link straight to the session whose summary explains the assessed
    dot, without the caller re-deriving "which session counted".
    """
    attempt = _latest_attempt_events(events)
    return attempt[0].conv_id if attempt else None
