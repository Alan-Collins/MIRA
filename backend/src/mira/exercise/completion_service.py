"""Assessed completion for whole batches of (student, exercise) pairs.

``state_aggregation.completion_summary`` is pure: it takes evidence events and
criterion *ids* that someone else already resolved. Every caller that starts
from exercise rows needs the same preamble — the exercise's ticked completion
criteria, the targeted-criteria fallback, and one evidence query per student —
so it lives here once. The student exercise list and the "My Skills" objective
cards both go through this resolver, which is what keeps the dot on a card and
the dot next to the same exercise under an objective from disagreeing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol, Sequence

from ..storage.course_repository import CourseRepository
from ..storage.exercise_repository import Exercise
from .state_aggregation import (
    CompletionSummary,
    completion_summary,
    ta_topic_completions,
)


class _Reference(Protocol):
    """The objective-reference shape this module reads.

    Structural so callers can pass their own model (the exercise routes hand in
    their pydantic ``ObjectiveReference``) without a conversion step.
    """

    objective_slug: str
    criterion_uids: list[str]


@dataclass(frozen=True)
class ObjectiveRef:
    objective_slug: str
    criterion_uids: list[str]


def decode_json_list(raw: str | None) -> list:
    try:
        value = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    return value if isinstance(value, list) else []


def completion_uids_from_exercise(ex: Exercise) -> list[str]:
    return [str(uid) for uid in decode_json_list(ex.completion_criterion_uids_json)]


def references_from_exercise(ex: Exercise) -> list[ObjectiveRef]:
    slugs = decode_json_list(ex.objective_ids_json)
    try:
        criterion_uids = json.loads(ex.objective_criteria_uids_json or "{}")
    except json.JSONDecodeError:
        criterion_uids = {}
    if not isinstance(criterion_uids, dict):
        criterion_uids = {}
    return [
        ObjectiveRef(
            objective_slug=str(slug),
            criterion_uids=list(criterion_uids.get(str(slug), [])),
        )
        for slug in slugs
    ]


async def targeted_criterion_uids(
    *,
    course_repo: CourseRepository,
    course_run_id: int | None,
    refs: Sequence[_Reference] | None,
) -> set[str]:
    """The set of criterion uids the exercise's objective references target.

    A reference with a non-empty ``criterion_uids`` targets exactly those; one with
    an empty list targets the whole objective rubric (all of its criteria).
    """
    allowed: set[str] = set()
    for ref in refs or []:
        slug = ref.objective_slug.strip()
        if not slug:
            continue
        if ref.criterion_uids:
            allowed.update(ref.criterion_uids)
        elif course_run_id is not None:
            objective = await course_repo.get_objective_by_slug(course_run_id, slug)
            if objective is not None:
                for crit in await course_repo.list_criteria_for_objective(objective.id):
                    allowed.add(crit.criterion_uid)
    return allowed


async def events_by_exercise(evidence_repo: Any | None, user_id: str) -> dict[int, list]:
    """This student's learning-evidence events, bucketed by exercise.

    One query for a whole page rather than one per card. A repo that isn't wired
    (minimal test apps) yields an empty map, so every exercise falls back to
    'not_applicable' — an absent signal rather than a lie.
    """
    buckets: dict[int, list] = {}
    if evidence_repo is None:
        return {}
    try:
        events = await evidence_repo.list_events(user_id=user_id)
    except AttributeError:
        return {}
    for event in events:
        if event.exercise_id is not None:
            buckets.setdefault(event.exercise_id, []).append(event)
    return buckets


class ExerciseCompletionResolver:
    """Assessed completion for one student across many exercises.

    Caches the uid→id lookups and each exercise's targeted-criteria set, so a
    page that shows the same criteria under several exercises pays for the
    resolution once.
    """

    def __init__(
        self,
        *,
        course_repo: CourseRepository,
        events_by_exercise: dict[int, list],
    ) -> None:
        self._course_repo = course_repo
        self._events = events_by_exercise
        self._criterion_id_by_uid: dict[str, int | None] = {}
        self._targeted_uids: dict[int, set[str]] = {}

    @classmethod
    async def build(
        cls, *, course_repo: CourseRepository, evidence_repo: Any, user_id: str
    ) -> "ExerciseCompletionResolver":
        return cls(
            course_repo=course_repo,
            events_by_exercise=await events_by_exercise(evidence_repo, user_id),
        )

    def events_for(self, exercise_id: int) -> list:
        return self._events.get(exercise_id, [])

    async def ids_for_uids(self, uids) -> set[int]:
        ids: set[int] = set()
        for uid in uids:
            if not isinstance(uid, str) or not uid:
                continue
            if uid not in self._criterion_id_by_uid:
                criterion = await self._course_repo.get_criterion_by_uid(uid)
                self._criterion_id_by_uid[uid] = criterion.id if criterion else None
            resolved = self._criterion_id_by_uid[uid]
            if resolved is not None:
                ids.add(resolved)
        return ids

    async def targeted_ids(self, ex: Exercise) -> set[int]:
        """Every criterion the exercise's primary objectives target.

        The fallback completion definition for exercises that configure none of
        their own — the same resolution the create/update routes validate
        completion ticks against, so the two can't drift.
        """
        if ex.id not in self._targeted_uids:
            self._targeted_uids[ex.id] = await targeted_criterion_uids(
                course_repo=self._course_repo,
                course_run_id=ex.course_run_id,
                refs=references_from_exercise(ex),
            )
        return await self.ids_for_uids(self._targeted_uids[ex.id])

    async def topic_completions(self, ex: Exercise) -> dict[str, CompletionSummary]:
        """Assessed completion per TA topic; empty for any other kind.

        Deliberately the same resolver as :meth:`summarize`, which counts what
        this returns — the topic cards and the exercise card resolve the same
        ticked criteria from the same cache, so neither can drift from the other.
        """
        return ta_topic_completions(
            ex,
            self.events_for(ex.id),
            selected_criterion_ids=await self.ids_for_uids(
                completion_uids_from_exercise(ex)
            ),
        )

    async def summarize(self, ex: Exercise) -> CompletionSummary:
        return completion_summary(
            ex,
            self.events_for(ex.id),
            selected_criterion_ids=await self.ids_for_uids(
                completion_uids_from_exercise(ex)
            ),
            targeted_criterion_ids=await self.targeted_ids(ex),
        )
