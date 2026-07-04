"""Student-facing post-session debrief derived from learning evidence events.

Closes the learning-by-teaching feedback loop for TA office-hours exercises:
after the evidence pipeline runs, the student can see per-topic coverage counts
and flagged objectives (misconception / not_known / unresolved) with pointers
to course materials — without ever exposing the hidden expected-component
rubric text (only counts and objective labels are surfaced).
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field

from ..storage.course_repository import CourseRepository
from ..storage.evidence_repository import EvidenceRepository, LearningEvidenceEvent
from ..storage.exercise_repository import Exercise

# Material pointers shown per flagged objective, at most.
_MAX_POINTERS_PER_ITEM = 3


class DebriefMaterialPointer(BaseModel):
    material_slug: str
    material_title: str
    anchor: str | None = None


class DebriefFlaggedItem(BaseModel):
    objective_slug: str
    objective_label: str
    status: Literal["misconception", "not_known", "unresolved"]
    # Tentative wording shown only for misconceptions; derived from the
    # student's own statements, never from rubric component text.
    note: str | None = None
    material_pointers: list[DebriefMaterialPointer] = Field(default_factory=list)


class DebriefTopic(BaseModel):
    topic_uid: str
    topic_question: str
    assessed: bool
    conv_id: str | None = None
    assessed_at: str | None = None
    covered_components: int = 0
    total_components: int = 0
    flagged: list[DebriefFlaggedItem] = Field(default_factory=list)
    # True when the topic's completion criteria were not all met AND the student
    # leaned on the popup mentor during the session — i.e. they did not
    # independently complete the objectives. Deterministic (no LLM pass).
    not_independently_completed: bool = False


class ExerciseDebrief(BaseModel):
    exercise_id: int
    needs_review: bool
    latest_event_id: int
    topics: list[DebriefTopic]


def _configured_topics(exercise: Exercise) -> list[tuple[str, str]]:
    """Return (uid, question) pairs from the exercise's TA topic config."""
    try:
        raw = json.loads(exercise.ta_topics_json or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(raw, list):
        return []
    topics: list[tuple[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        uid = item.get("uid")
        question = item.get("question")
        if isinstance(uid, str) and uid and isinstance(question, str):
            topics.append((uid, question))
    return topics


def _completion_topic_uid(event: LearningEvidenceEvent) -> str | None:
    if event.evidence_kind != "completion_signal":
        return None
    source = event.source_json if isinstance(event.source_json, dict) else {}
    uid = source.get("ta_topic_uid")
    return uid if isinstance(uid, str) and uid else None


def _objective_slug(event: LearningEvidenceEvent) -> str:
    source = event.source_json if isinstance(event.source_json, dict) else {}
    slug = source.get("objective_slug")
    return slug if isinstance(slug, str) else ""


def _latest_conv_for_topic(
    topic_uid: str,
    events_by_conv: dict[str, list[LearningEvidenceEvent]],
    topic_by_conv: dict[str, str | None],
) -> str | None:
    """Pick the conversation whose newest topic-relevant event is most recent.

    An event is relevant when it is a completion signal for this topic, or
    when it belongs to a conversation whose session is bound to this topic
    (covers misconception-only pipeline runs).
    """
    best_conv: str | None = None
    best_event_id = -1
    for conv_id, conv_events in events_by_conv.items():
        session_topic = topic_by_conv.get(conv_id)
        relevant = [
            event
            for event in conv_events
            if _completion_topic_uid(event) == topic_uid
            or (session_topic == topic_uid and _completion_topic_uid(event) is None)
        ]
        if not relevant:
            continue
        newest = max(event.id for event in relevant)
        if newest > best_event_id:
            best_event_id = newest
            best_conv = conv_id
    return best_conv


def _latest_assessment(
    topic_uid: str, conv_events: list[LearningEvidenceEvent]
) -> dict[str, LearningEvidenceEvent]:
    """Latest completion event per expected component within one conversation.

    The pipeline normalizer writes a complete component set per assessed
    topic, so keeping the newest event per component key reflects the most
    recent assessment even across incremental pipeline batches.
    """
    latest: dict[str, LearningEvidenceEvent] = {}
    for event in conv_events:
        if _completion_topic_uid(event) != topic_uid:
            continue
        source = event.source_json if isinstance(event.source_json, dict) else {}
        component = source.get("expected_component")
        if not isinstance(component, str) or not component:
            continue
        key = f"{_objective_slug(event)}\n{component}"
        current = latest.get(key)
        if current is None or event.id > current.id:
            latest[key] = event
    return latest


async def _flagged_items(
    *,
    assessment: dict[str, LearningEvidenceEvent],
    conv_events: list[LearningEvidenceEvent],
    course_repo: CourseRepository | None,
    exercise: Exercise,
    include_materials: bool,
) -> list[DebriefFlaggedItem]:
    # Misconceptions: newest interpretation per objective across all batches
    # of the conversation (incremental runs only emit net-new signal). A
    # misconception the student cleared this session is no longer worth flagging.
    resolved_uids = {
        event.resolves_event_uid
        for event in conv_events
        if event.status == "misconception_resolved" and event.resolves_event_uid
    }
    misconceptions: dict[str, LearningEvidenceEvent] = {}
    for event in conv_events:
        if event.status != "misconception" or event.evidence_kind == "completion_signal":
            continue
        if event.event_uid in resolved_uids:
            continue
        slug = _objective_slug(event)
        if not slug:
            continue
        current = misconceptions.get(slug)
        if current is None or event.id > current.id:
            misconceptions[slug] = event

    # Unresolved/not_known components aggregate to one generic item per
    # objective — never per-component text or interpretations (rubric stays
    # hidden). unresolved outranks not_known; a misconception flag for the
    # same objective replaces the generic item entirely.
    generic: dict[str, str] = {}
    for event in assessment.values():
        if event.status not in ("not_known", "unresolved"):
            continue
        slug = _objective_slug(event)
        if not slug or slug in misconceptions:
            continue
        if event.status == "unresolved" or generic.get(slug) != "unresolved":
            generic[slug] = event.status

    items: list[DebriefFlaggedItem] = []
    for slug, event in sorted(misconceptions.items()):
        items.append(
            DebriefFlaggedItem(
                objective_slug=slug,
                objective_label=await _objective_label(course_repo, exercise, event, slug),
                status="misconception",
                note=event.interpretation,
                material_pointers=await _material_pointers(
                    course_repo, exercise, event, slug, include_materials
                ),
            )
        )
    for slug, status in sorted(generic.items()):
        event = next(
            e for e in assessment.values()
            if _objective_slug(e) == slug and e.status in ("not_known", "unresolved")
        )
        items.append(
            DebriefFlaggedItem(
                objective_slug=slug,
                objective_label=await _objective_label(course_repo, exercise, event, slug),
                status=status,  # type: ignore[arg-type]
                material_pointers=await _material_pointers(
                    course_repo, exercise, event, slug, include_materials
                ),
            )
        )
    return items


async def _resolve_objective(
    course_repo: CourseRepository | None,
    exercise: Exercise,
    event: LearningEvidenceEvent,
    slug: str,
):
    if course_repo is None:
        return None
    if event.objective_id is not None:
        objective = await course_repo.get_objective(event.objective_id)
        if objective is not None:
            return objective
    if exercise.course_run_id is not None and slug:
        return await course_repo.get_objective_by_slug(exercise.course_run_id, slug)
    return None


async def _objective_label(
    course_repo: CourseRepository | None,
    exercise: Exercise,
    event: LearningEvidenceEvent,
    slug: str,
) -> str:
    objective = await _resolve_objective(course_repo, exercise, event, slug)
    if objective is not None:
        return objective.label
    return slug.replace("-", " ").title()


async def _material_pointers(
    course_repo: CourseRepository | None,
    exercise: Exercise,
    event: LearningEvidenceEvent,
    slug: str,
    include_materials: bool,
) -> list[DebriefMaterialPointer]:
    if not include_materials or course_repo is None:
        return []
    objective = await _resolve_objective(course_repo, exercise, event, slug)
    if objective is None:
        return []
    pointers: list[DebriefMaterialPointer] = []
    seen: set[tuple[str, str | None]] = set()
    titles: dict[int, tuple[str, str]] = {}
    for summary in await course_repo.list_summaries_for_objective(objective.id):
        if summary.source_material_id not in titles:
            material = await course_repo.get_material(summary.source_material_id)
            if material is None:
                continue
            titles[summary.source_material_id] = (material.slug, material.title)
        material_slug, material_title = titles[summary.source_material_id]
        key = (material_slug, summary.source_anchor)
        if key in seen:
            continue
        seen.add(key)
        pointers.append(
            DebriefMaterialPointer(
                material_slug=material_slug,
                material_title=material_title,
                anchor=summary.source_anchor,
            )
        )
        if len(pointers) >= _MAX_POINTERS_PER_ITEM:
            break
    return pointers


async def build_exercise_debrief(
    *,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository | None,
    conv_repo,
    exercise: Exercise,
    user_id: str,
    include_materials: bool = True,
) -> ExerciseDebrief | None:
    """Build the post-session debrief for one student and exercise.

    Returns None when the exercise has no TA topics configured or the
    evidence pipeline has produced no events yet for this student.
    """
    topics = _configured_topics(exercise)
    if not topics:
        return None
    events = await evidence_repo.list_events(user_id=user_id, exercise_id=exercise.id)
    if not events:
        return None

    events_by_conv: dict[str, list[LearningEvidenceEvent]] = {}
    for event in events:
        if event.conv_id is not None:
            events_by_conv.setdefault(event.conv_id, []).append(event)

    sessions = await conv_repo.list_sessions_for_exercise_user(user_id, exercise.id)
    topic_by_conv: dict[str, str | None] = {s.conv_id: s.topic_uid for s in sessions}

    # Parent (topic-session) conversations during which the student leaned on the
    # popup mentor. One batched query; drives the "did not independently complete"
    # marker below.
    popup_assisted_convs = await evidence_repo.list_popup_assisted_parent_conv_ids(
        user_id=user_id, exercise_id=exercise.id
    )

    debrief_topics: list[DebriefTopic] = []
    needs_review = False
    for topic_uid, question in topics:
        conv_id = _latest_conv_for_topic(topic_uid, events_by_conv, topic_by_conv)
        if conv_id is None:
            debrief_topics.append(
                DebriefTopic(topic_uid=topic_uid, topic_question=question, assessed=False)
            )
            continue
        conv_events = events_by_conv[conv_id]
        assessment = _latest_assessment(topic_uid, conv_events)
        flagged = await _flagged_items(
            assessment=assessment,
            conv_events=conv_events,
            course_repo=course_repo,
            exercise=exercise,
            include_materials=include_materials,
        )
        needs_review = needs_review or bool(flagged)
        covered = sum(
            1 for event in assessment.values() if event.status == "addressed"
        )
        total = len(assessment)
        # "Did not independently complete": completion criteria exist and were not
        # all met, and the popup mentor was used during this topic's session.
        not_independently_completed = (
            total > 0 and covered < total and conv_id in popup_assisted_convs
        )
        debrief_topics.append(
            DebriefTopic(
                topic_uid=topic_uid,
                topic_question=question,
                assessed=True,
                conv_id=conv_id,
                assessed_at=max(
                    (event.created_at for event in conv_events), default=None
                ),
                covered_components=covered,
                total_components=total,
                flagged=flagged,
                not_independently_completed=not_independently_completed,
            )
        )

    return ExerciseDebrief(
        exercise_id=exercise.id,
        needs_review=needs_review,
        latest_event_id=max(event.id for event in events),
        topics=debrief_topics,
    )
