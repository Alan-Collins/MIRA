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


def has_kind_completion_definition(exercise: Exercise) -> bool:
    """Public alias of :func:`_has_kind_completion_definition`.

    The summarizer writes an objective-free completion event only for exercises
    this says have a deterministic verdict, so the write side and the read side
    cannot disagree about which exercises carry one.
    """
    return _has_kind_completion_definition(exercise)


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
    return CompletionSummary(
        state=_state_for(len(met), total), met_count=len(met), total_count=total
    )


def _state_for(met: int, total: int) -> str:
    if total > 0 and met >= total:
        return "met"
    return "partial" if met else "none"


# A filled dot means the student *explained* the expected answer. The other two
# component statuses are both failures to, and differ only in whether the
# transcript says so: `not_known` is the student stating they cannot explain it
# or abandoning it, `unresolved` is the session never reaching it.
#
# This is deliberately stricter than the pipeline's own `ta_topic_status`, which
# calls a topic complete on addressed-or-not_known — a session that reached a
# conclusion on every point. That is a fair reading of "completion", but it is
# not what a student reads a filled circle to mean: answering "I don't know" to
# every expected answer would fill it. The debrief already counts only
# `addressed` in "N of M key ideas covered"; the card now agrees with it.
_RESOLVED_COMPONENT_STATUSES = {"addressed"}


def _topic_conv_ids(
    events: list[LearningEvidenceEvent], topic_uids: list[str]
) -> dict[str, str]:
    """The conversation each topic was last assessed in.

    Only completion-signal evidence names its topic; ordinary objective evidence
    carries a ``conv_id`` and nothing else. Since an office-hours session always
    produces completion signals for the topic it is bound to, they are what maps
    the rest of that session's evidence onto a topic — without this module
    needing the sessions table.
    """
    latest: dict[str, tuple[tuple[str, int], str]] = {}
    for event in events:
        uid = _source(event).get("ta_topic_uid")
        if not isinstance(uid, str) or uid not in topic_uids:
            continue
        if event.conv_id is None:
            continue
        key = _recency(event)
        current = latest.get(uid)
        if current is None or key > current[0]:
            latest[uid] = (key, event.conv_id)
    return {uid: conv for uid, (_, conv) in latest.items()}


def _topic_component_summary(
    conv_events: list[LearningEvidenceEvent], topic_uid: str
) -> CompletionSummary | None:
    """One topic's expected-answer coverage within a single session.

    Keeps the newest verdict per expected answer, since incremental passes over a
    growing session re-emit the whole set. Returns None when the session recorded
    no component breakdown at all, leaving the caller its coarser fallback.
    """
    latest: dict[str, tuple[tuple[str, int], str]] = {}
    for event in conv_events:
        source = _source(event)
        if source.get("ta_topic_uid") != topic_uid:
            continue
        component = source.get("expected_component")
        if not isinstance(component, str) or not component:
            continue
        key = _recency(event)
        current = latest.get(component)
        if current is None or key > current[0]:
            latest[component] = (key, event.status)
    if not latest:
        return None
    met = sum(
        1 for _, status in latest.values()
        if status in _RESOLVED_COMPONENT_STATUSES
    )
    total = len(latest)
    return CompletionSummary(state=_state_for(met, total), met_count=met, total_count=total)


def _topic_recorded_verdict(
    conv_events: list[LearningEvidenceEvent], topic_uid: str
) -> CompletionSummary:
    """Fallback for a session with no component breakdown: the topic-level verdict
    the pipeline recorded. Met or not, with no fraction to quote.

    Reached only for evidence the normalizer did not write, since it always emits
    a complete component set alongside a topic verdict. Note it therefore carries
    the pipeline's looser rule (see ``_RESOLVED_COMPONENT_STATUSES``) — there is
    nothing finer to read here, and reporting "none" for a topic the pipeline
    called complete would be the worse of the two inaccuracies.
    """
    latest: tuple[tuple[str, int], str] | None = None
    for event in conv_events:
        source = _source(event)
        if source.get("ta_topic_uid") != topic_uid:
            continue
        status = source.get("ta_topic_status")
        if not isinstance(status, str):
            continue
        key = _recency(event)
        if latest is None or key > latest[0]:
            latest = (key, status)
    if latest is not None and latest[1] == "complete":
        return CompletionSummary(state="met")
    return CompletionSummary(state="none")


def ta_topic_completions(
    exercise: Exercise,
    events: list[LearningEvidenceEvent],
    *,
    selected_criterion_ids: set[int],
) -> dict[str, CompletionSummary]:
    """Assessed completion for **each** topic of an office-hours exercise.

    This is the rule itself; ``completion_summary`` is a count over what this
    returns, so the dot on a topic card and the dot on the exercise card above it
    are the same computation and cannot drift. Every configured topic gets an
    entry, in configuration order, whether or not the student has been there.

    Precedence within a topic follows the exercise-level one: ticked completion
    criteria replace the expected-answer definition, and are counted *within that
    topic's own session* — an office-hours exercise is one session per topic, so
    "did it in one attempt" is a statement about a topic, never about the
    exercise. Otherwise the topic's expected answers are the definition.

    Popup-mentor evidence is excluded here as well as in ``completion_summary``,
    since either may be called first.
    """
    topic_uids = topic_uids_from_exercise(exercise)
    if not topic_uids:
        return {}
    events = [event for event in events if not _is_popup(event)]
    conv_by_topic = _topic_conv_ids(events, topic_uids)
    events_by_conv: dict[str, list[LearningEvidenceEvent]] = {}
    for event in events:
        if event.conv_id is not None:
            events_by_conv.setdefault(event.conv_id, []).append(event)

    summaries: dict[str, CompletionSummary] = {}
    for uid in topic_uids:
        conv_id = conv_by_topic.get(uid)
        conv_events = events_by_conv.get(conv_id, []) if conv_id else []
        if selected_criterion_ids:
            summaries[uid] = _count_met(conv_events, selected_criterion_ids)
        else:
            summaries[uid] = (
                _topic_component_summary(conv_events, uid)
                or _topic_recorded_verdict(conv_events, uid)
            )
    return summaries


def _ta_topic_rollup(
    exercise: Exercise,
    events: list[LearningEvidenceEvent],
    *,
    selected_criterion_ids: set[int],
) -> CompletionSummary:
    """Completion across an office-hours exercise's topics.

    Office-hours sessions are per topic, so no single session can complete a
    multi-topic exercise: the exercise is as complete as the number of its topics
    that are, which is what makes the card above readable as a summary of the
    topic cards below.
    """
    topics = ta_topic_completions(
        exercise, events, selected_criterion_ids=selected_criterion_ids
    )
    met = sum(1 for summary in topics.values() if summary.state == "met")
    total = len(topics)
    return CompletionSummary(state=_state_for(met, total), met_count=met, total_count=total)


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
    and wins, so it is checked first here, then the per-kind signal. Office hours
    is lifted above both — not as an exception to that precedence but because it
    is applied per *topic* there (``ta_topic_completions``, which honours ticked
    criteria within each topic's own session) and this function counts topics.
    An office-hours exercise is one session per topic, so scoping the whole
    exercise to a single latest attempt discarded every criterion the student had
    proved in the topics they finished earlier. The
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

    if exercise.kind == "ta_office_hours" and topic_uids_from_exercise(exercise):
        return _ta_topic_rollup(
            exercise, events, selected_criterion_ids=selected_criterion_ids
        )

    if selected_criterion_ids and exercise.kind != "ai_assisted_dev":
        return _count_met(_latest_attempt_events(events), selected_criterion_ids)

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
