"""Backend-gated mentor learning and course context helpers."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from ..course.visibility import assignment_solution_visible, is_window_visible
from ..exercise.completion_service import ExerciseCompletionResolver
from ..exercise.state_aggregation import aggregate_state
from ..storage.course_repository import CourseAssignment, CourseRepository
from ..storage.evidence_repository import EvidenceRepository
from ..storage.exercise_repository import ExerciseRepository
from ..storage.optout_repository import student_optout_enabled
from ..storage.profile_repository import ProfileRepository
from .state_service import LearningStateService

# Recommendation priority for the objectives overview: active gaps first, mastered last.
# Objectives with no evidence are reported as "untouched".
_OVERVIEW_STATE_RANK = {
    "misconception": 0,
    "struggling": 1,
    "partial": 2,
    "untouched": 3,
    "mastered": 4,
}

# Per-summary cap, in characters. Truncation preserves sentence boundaries.
_SUMMARY_BODY_CAP = 600

# Default and hard cap for material-section excerpts, in characters.
_SECTION_EXCERPT_TARGET = 1500
_SECTION_EXCERPT_CAP = 3000


def _solution_locked_reason(assignment: CourseAssignment, at: datetime) -> str | None:
    if assignment_solution_visible(assignment.solution_visible_from, at):
        return None
    if assignment.solution_visible_from:
        return "before_solution_visible_from"
    return "no_solution_visible_from"


async def get_student_learning_brief(
    *,
    state_service: LearningStateService,
    user_id: str,
    course_run_id: int | None = None,
) -> dict[str, Any]:
    return await state_service.learning_brief(
        user_id=user_id,
        course_run_id=course_run_id,
    )


async def get_objective_history(
    *,
    state_service: LearningStateService,
    user_id: str,
    objective_id: int,
) -> dict[str, Any]:
    return await state_service.objective_history(
        user_id=user_id,
        objective_id=objective_id,
    )


def _module_started(starts_at: str | None, now: datetime) -> bool:
    """True if a module's start has passed (or it has no start / is course-wide)."""
    if not starts_at:
        return True
    parsed = datetime.fromisoformat(starts_at)
    if parsed.tzinfo is None and now.tzinfo is not None:
        parsed = parsed.replace(tzinfo=now.tzinfo)
    return now >= parsed


def _derive_language(targeting_exercises: list[Any]) -> str | None:
    """The single distinct code language among targeting exercises, else None.

    An objective like "reading and writing files" names no language; the language
    is the one its exercises are written in. When the targeting exercises agree on
    one non-null ``starter_code_language`` we use it; ambiguity or absence yields
    None (the test-out UI then falls back to a default and the student can switch).
    """
    langs = {
        ex.starter_code_language
        for ex in targeting_exercises
        if getattr(ex, "starter_code_language", None)
    }
    return next(iter(langs)) if len(langs) == 1 else None


@dataclass(frozen=True)
class CriterionState:
    """One mastery criterion plus the student's current state on it."""

    criterion: "Any"
    student_state: str
    # True when the current `partial` was a mentor-assisted mastery capped pending
    # an unassisted re-demonstration (see LearningStateService.derive_objective).
    pending_unassisted: bool = False


@dataclass(frozen=True)
class ObjectiveEntry:
    """One started, non-excluded objective plus the student's state on it.

    Shared between the mentor ``get_objectives_overview`` tool and the student-facing
    objectives view. Carries ``module_id`` so the latter can group by module, a
    derived code ``language`` for test-out, and the per-criterion states (``criteria``)
    that both surfaces render. The rendered ``objective`` dict exposes only the
    objective's label/slug/description, never criterion-level grading text.
    """

    objective: "Any"
    student_state: str
    targeting_exercises: list[dict[str, Any]]
    language: str | None = None
    opted_out: bool = False
    criteria: tuple[CriterionState, ...] = ()

    @property
    def module_id(self) -> int | None:
        return self.objective.module_id

    def criteria_payload(self, *, include_verb: bool = False) -> list[dict[str, Any]]:
        """Per-criterion ``label`` + ``student_state`` (rubric descriptions withheld).

        ``include_verb`` adds the criterion's verb class. The mentor needs it —
        the authoring guide routes exercise kind by verb and
        ``evaluate_verb_kind_fit`` blocks creation on it, so without the field
        the mentor can only guess the classification from the label and learns it
        guessed wrong when the create tool refuses. The student's My Skills view
        passes ``False``: the verb is an internal taxonomy, not something a
        learner reads.
        """
        payload: list[dict[str, Any]] = []
        for cs in self.criteria:
            entry = {
                "label": cs.criterion.label,
                "position": cs.criterion.position,
                "student_state": cs.student_state,
                "pending_unassisted": cs.pending_unassisted,
            }
            if include_verb:
                entry["verb"] = cs.criterion.verb
            payload.append(entry)
        return payload

    def render(self) -> dict[str, Any]:
        return {
            "objective": {
                "slug": self.objective.slug,
                "label": self.objective.label,
                "description": self.objective.description,
            },
            "student_state": self.student_state,
            "targeting_exercises": self.targeting_exercises,
        }


async def build_objective_entries(
    *,
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
    evidence_repo: EvidenceRepository,
    profile_repo: ProfileRepository,
    user_id: str,
    run: Any,
    at: datetime,
    opted_out_ids: set[int] | None = None,
    state_repo: Any | None = None,
) -> list[ObjectiveEntry]:
    """Approved, non-excluded objectives whose module has started, with student state.

    The student's state is ``"untouched"`` when there is no evidence. Excluded and
    not-yet-taught (future-module) objectives are omitted, so neither mentor
    recommendations nor the student view surface future material.

    Each targeting exercise carries the same two signals its card shows — the
    student's own ``state`` and the assessed ``completion`` — so "My Skills"
    reads exactly like the exercise list. ``state_repo`` supplies the first;
    without it every exercise reports ``not_started``.
    """
    coverage = await course_repo.objective_coverage(run.id, exercise_repo=exercise_repo)
    module_starts = {m.id: m.starts_at for m in await course_repo.list_modules(run.id)}
    states = await evidence_repo.list_objective_states(user_id=user_id, course_run_id=run.id)
    status_by_objective = {s.objective_id: s.current_status for s in states}
    criterion_states = await evidence_repo.list_criterion_states(
        user_id=user_id, course_run_id=run.id
    )
    status_by_criterion = {cs.criterion_id: cs.current_status for cs in criterion_states}
    pending_by_criterion = {cs.criterion_id: cs.pending_unassisted for cs in criterion_states}
    # Criteria carrying an open belief gap. A student whose only statement about a
    # criterion was *wrong* was shown a half-filled "In progress" dot, while the
    # objective above it already read "Needs work" from the same ledger entry.
    #
    # A display overlay, not a stored status: the ledger stays the single authority
    # for `misconception`, so there is never a second path to that status for the
    # two to drift apart on. Only about half of misconceptions carry a criterion
    # today (the prompt asks for the tag when one plainly fits), and one without it
    # still blocks the objective — it just cannot light up a specific row.
    misconception_criterion_ids = {
        event.criterion_id
        for event in await evidence_repo.list_open_misconceptions(
            user_id=user_id, course_run_id=run.id
        )
        if event.criterion_id is not None
    }
    completed_exercise_ids = {
        ex["id"] for ex in await profile_repo.list_exercises_with_sessions(user_id)
    }
    completion = await ExerciseCompletionResolver.build(
        course_repo=course_repo, evidence_repo=evidence_repo, user_id=user_id
    )
    state_rows_by_exercise: dict[int, list] = {}
    if state_repo is not None:
        for row in await state_repo.list_for_user(user_id):
            state_rows_by_exercise.setdefault(row.exercise_id, []).append(row)

    entries: list[ObjectiveEntry] = []
    for c in coverage:
        obj = c.objective
        if obj.practice_excluded:
            continue
        if obj.module_id is not None and not _module_started(
            module_starts.get(obj.module_id), at
        ):
            continue
        targeting = [
            {
                "exercise_id": ex.id,
                "title": ex.title,
                "kind": ex.kind,
                # "has the student ever been here", not "did they finish it" —
                # kept for recommendation ordering only. `state` and
                # `completion` are what a surface should render.
                "student_completed": ex.id in completed_exercise_ids,
                "state": aggregate_state(ex, state_rows_by_exercise.get(ex.id, [])),
                "completion": vars(await completion.summarize(ex)),
            }
            for ex in c.targeting_exercises
        ]
        criteria = tuple(
            CriterionState(
                criterion=crit,
                student_state=(
                    "misconception"
                    if crit.id in misconception_criterion_ids
                    else status_by_criterion.get(crit.id, "not_observed")
                ),
                pending_unassisted=pending_by_criterion.get(crit.id, False),
            )
            for crit in await course_repo.list_criteria_for_objective(obj.id)
        )
        entries.append(
            ObjectiveEntry(
                objective=obj,
                student_state=status_by_objective.get(obj.id, "untouched"),
                targeting_exercises=targeting,
                language=_derive_language(c.targeting_exercises),
                opted_out=obj.id in (opted_out_ids or set()),
                criteria=criteria,
            )
        )
    return entries


async def build_reference_topics(
    *,
    course_repo: CourseRepository,
    run: Any,
    at: datetime,
) -> list[dict[str, Any]]:
    """Practice-excluded objectives of started modules, as reference-only topics.

    These are taught but deliberately not assessed (e.g. covered in materials so students
    are aware of them, or unobservable in MIRA). They carry no mastery state and target no
    exercise, so they never belong in the recommendation list — but the mentor may still be
    asked about them, and their materials are indexed, so we surface them (label,
    description, criteria labels) in a clearly separate bucket. Future-module topics stay
    hidden, like all not-yet-taught content.
    """
    module_starts = {m.id: m.starts_at for m in await course_repo.list_modules(run.id)}
    topics: list[dict[str, Any]] = []
    for obj in await course_repo.list_objectives(run.id):
        if obj.status != "approved" or not obj.practice_excluded:
            continue
        if obj.module_id is not None and not _module_started(
            module_starts.get(obj.module_id), at
        ):
            continue
        criteria = await course_repo.list_criteria_for_objective(obj.id)
        topics.append(
            {
                "objective": {
                    "slug": obj.slug,
                    "label": obj.label,
                    "description": obj.description,
                },
                "criteria": [{"label": c.label} for c in criteria],
            }
        )
    topics.sort(key=lambda t: t["objective"]["slug"])
    return topics


# Criterion states that count as a weak spot under an objective, surfaced in the
# map as a count so a gap inside a healthy-looking objective is not hidden by the
# map carrying no criteria.
_WEAK_CRITERION_STATES = frozenset({"misconception", "struggling", "partial"})


async def get_objectives_overview(
    *,
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
    evidence_repo: EvidenceRepository,
    profile_repo: ProfileRepository,
    user_id: str,
    course_run_slug: str,
    at: datetime,
    optout_repo: Any | None = None,
    config_repo: Any | None = None,
    objective_slugs: list[str] | None = None,
) -> dict[str, Any]:
    """The objective map for a run, scoped to active-or-past modules, at one of two depths.

    Per approved, non-excluded objective whose module has started: the student's current
    state (``"untouched"`` when there is no evidence), the manager exercises targeting it,
    and whether the student has done each. Excluded, not-yet-taught, and student-opted-out
    objectives are omitted, so recommendations never contradict manager intent, surface
    future material, or nag about objectives the student has dismissed.

    **The map** (no ``objective_slugs``) carries no criteria: each objective gets a
    ``weak_criterion_count`` and a ``pending_unassisted`` flag instead, targeting
    exercises are reduced to title/kind/done, and reference topics to their names. It
    used to carry every criterion of every objective — 68k characters for a
    44-objective course, most of it for objectives the mentor never looked at, replayed
    on every later call in the conversation.

    **The detail** (``objective_slugs`` given) returns just those objectives in full —
    criteria with verb and per-criterion state, full targeting exercises — plus any
    requested reference topics with their criteria labels. Slugs that name nothing
    practisable or referenceable *now* are listed under ``not_found``; a
    not-yet-started module stays hidden at every depth.
    """
    run = await course_repo.get_run_by_slug(course_run_slug)
    if run is None:
        return {"error": "course_run_not_found", "course_run_slug": course_run_slug}

    opted_out_ids: set[int] = set()
    if optout_repo is not None and await student_optout_enabled(config_repo):
        opted_out_ids = await optout_repo.list_optouts(user_id)

    entries = await build_objective_entries(
        course_repo=course_repo,
        exercise_repo=exercise_repo,
        evidence_repo=evidence_repo,
        profile_repo=profile_repo,
        user_id=user_id,
        run=run,
        at=at,
        opted_out_ids=opted_out_ids,
    )
    # Which module each objective sits in, and the code language that module's
    # exercises use (module override, else section). An objective's label rarely
    # names its language, and a mentor left to guess from the slug turned a
    # request for Bash loops into Python ones.
    sections = {sec.id: sec for sec in await course_repo.list_sections(run.id)}
    module_meta: dict[int, tuple[str, str | None]] = {}
    for module in await course_repo.list_modules(run.id):
        section = sections.get(module.section_id)
        module_meta[module.id] = (
            module.slug,
            module.language or (section.language if section is not None else None),
        )
    # Opted-out objectives are dropped from the mentor's recommendations, exactly
    # like manager-excluded ones; the student still sees them (marked) in My Skills.
    visible = [entry for entry in entries if not entry.opted_out]
    reference_topics = await build_reference_topics(
        course_repo=course_repo, run=run, at=at
    )

    def _placed(entry, payload: dict[str, Any]) -> dict[str, Any]:
        module_slug, language = module_meta.get(entry.objective.module_id, (None, None))
        payload["module_slug"] = module_slug
        payload["language"] = language
        return payload

    wanted = [s.strip() for s in (objective_slugs or []) if isinstance(s, str) and s.strip()]
    if wanted:
        by_slug = {entry.objective.slug: entry for entry in visible}
        topics_by_slug = {t["objective"]["slug"]: t for t in reference_topics}
        detailed = []
        detailed_topics = []
        not_found = []
        for slug in dict.fromkeys(wanted):
            if slug in by_slug:
                entry = by_slug[slug]
                payload = entry.render()
                payload["criteria"] = entry.criteria_payload(include_verb=True)
                detailed.append(_placed(entry, payload))
            elif slug in topics_by_slug:
                detailed_topics.append(topics_by_slug[slug])
            else:
                not_found.append(slug)
        return {
            "course_run": {"slug": run.slug, "title": run.title},
            "objectives": detailed,
            "reference_topics": detailed_topics,
            "not_found": not_found,
        }

    rendered = []
    for entry in visible:
        payload = {
            "objective": {
                "slug": entry.objective.slug,
                "label": entry.objective.label,
                "description": entry.objective.description,
            },
            "student_state": entry.student_state,
            "weak_criterion_count": sum(
                1 for cs in entry.criteria if cs.student_state in _WEAK_CRITERION_STATES
            ),
            "pending_unassisted": any(cs.pending_unassisted for cs in entry.criteria),
            "targeting_exercises": [
                {
                    "title": ex["title"],
                    "kind": ex["kind"],
                    "student_completed": ex["student_completed"],
                }
                for ex in entry.targeting_exercises
            ],
        }
        rendered.append(_placed(entry, payload))
    rendered.sort(
        key=lambda e: (
            _OVERVIEW_STATE_RANK.get(e["student_state"], 3),
            0 if any(not t["student_completed"] for t in e["targeting_exercises"]) else 1,
            e["objective"]["slug"],
        )
    )

    # Active off-rubric signal: anchors (course-run level) and open threads. Lets
    # the mentor teach from durable learner facts ("knows Rust") and pick up loose
    # ends the rubric doesn't capture.
    slug_by_objective_id = {e.objective.id: e.objective.slug for e in entries}
    notes = await evidence_repo.list_learning_notes(
        user_id=user_id, course_run_id=run.id, status="active"
    )
    learning_notes = [
        {
            "kind": note.kind,
            "body": note.body,
            "objective_slug": slug_by_objective_id.get(note.objective_id),
        }
        for note in notes
    ]
    # Misconceptions are the event ledger (source of truth), not notes; surface
    # the still-open ones so the mentor sees current belief gaps.
    open_misconceptions = await evidence_repo.list_open_misconceptions(
        user_id=user_id, course_run_id=run.id
    )
    learning_notes.extend(
        {
            "kind": "misconception",
            "body": mc.interpretation,
            "objective_slug": slug_by_objective_id.get(mc.objective_id),
        }
        for mc in open_misconceptions
    )

    return {
        "course_run": {"slug": run.slug, "title": run.title},
        "objectives": rendered,
        # Names only: a reference topic's criteria come on request.
        "reference_topics": [{"objective": t["objective"]} for t in reference_topics],
        "learning_notes": learning_notes,
    }


async def get_recent_learning_evidence(
    *,
    evidence_repo: EvidenceRepository,
    user_id: str,
    course_run_id: int | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    events = await evidence_repo.list_recent_events(
        user_id=user_id,
        course_run_id=course_run_id,
        limit=limit,
    )
    return {
        "user_id": user_id,
        "events": [asdict(event) for event in events],
    }


async def get_current_course_context(
    *,
    course_repo: CourseRepository,
    course_run_slug: str,
    at: datetime,
) -> dict[str, Any]:
    run = await course_repo.get_run_by_slug(course_run_slug)
    if run is None:
        raise ValueError(f"course run not found: {course_run_slug}")
    preview = await course_repo.preview_visibility(run.id, now=at)

    modules_by_id: dict[int, str] = {}
    for module in await course_repo.list_modules(run.id):
        modules_by_id[module.id] = module.slug

    materials: list[dict[str, Any]] = []
    for item in preview.materials:
        if not item.visible:
            continue
        record = item.record
        module_slug = modules_by_id.get(record.module_id) if record.module_id else None
        materials.append(
            {
                "slug": record.slug,
                "title": record.title,
                "module_slug": module_slug,
            }
        )

    assignments: list[dict[str, Any]] = []
    for item in preview.assignments:
        record = item.record
        assignments.append(
            {
                "slug": record.slug,
                "title": record.title,
                "due_at": record.due_at,
                "release_at": record.release_at,
                "visible": item.visible,
                "solution_visible": assignment_solution_visible(
                    record.solution_visible_from, at
                ),
                "lock_reason": item.reason if not item.visible else None,
            }
        )

    return {
        "course_run": {"slug": run.slug, "title": run.title},
        "materials": materials,
        "assignments": assignments,
        "withheld_content_summary": (
            "Material bodies and assignment prompts are available via "
            "get_objective_summary / get_assignment_context."
        ),
    }


def _truncate_to_sentence(text: str, cap: int) -> str:
    """Trim ``text`` to at most ``cap`` characters, preferring a sentence boundary."""
    if len(text) <= cap:
        return text
    head = text[:cap]
    for sep in (". ", "! ", "? ", "\n"):
        idx = head.rfind(sep)
        if idx >= cap // 2:
            return head[: idx + 1].rstrip()
    return head.rstrip()


def truncate_summary_body(text: str) -> str:
    """Trim an objective material summary with the shared mentor-summary cap."""
    return _truncate_to_sentence(text, _SUMMARY_BODY_CAP)


async def get_objective_summary(
    *,
    course_repo: CourseRepository,
    course_run_slug: str,
    objective_slug: str,
) -> dict[str, Any]:
    """Return objective, mastery criteria, and per-summary digests for the mentor."""
    run = await course_repo.get_run_by_slug(course_run_slug)
    if run is None:
        return {"error": "course_run_not_found", "course_run_slug": course_run_slug}
    objective = await course_repo.get_objective_by_slug(run.id, objective_slug)
    if objective is None:
        return {"error": "objective_not_found", "objective_slug": objective_slug}

    criteria = await course_repo.list_criteria_for_objective(objective.id)
    criteria_by_id = {c.id: c for c in criteria}

    summaries = await course_repo.list_summaries_for_objective(objective.id)
    # Resolve materials we touch.
    material_slugs: dict[int, str] = {}
    for summary in summaries:
        if summary.source_material_id in material_slugs:
            continue
        material = await course_repo.get_material(summary.source_material_id)
        if material is not None:
            material_slugs[summary.source_material_id] = material.slug

    summary_digests: list[dict[str, Any]] = []
    for summary in summaries:
        criterion_position = (
            criteria_by_id[summary.criterion_id].position
            if summary.criterion_id is not None and summary.criterion_id in criteria_by_id
            else None
        )
        summary_digests.append(
            {
                "criterion_position": criterion_position,
                "summary_body": _truncate_to_sentence(
                    summary.summary_body, _SUMMARY_BODY_CAP
                ),
                "source_material_slug": material_slugs.get(summary.source_material_id, ""),
                "source_anchor": summary.source_anchor,
                "support_status": summary.support_status,
            }
        )

    return {
        "objective": {
            "slug": objective.slug,
            "label": objective.label,
            "description": objective.description,
        },
        "criteria": [
            {
                "position": c.position,
                "label": c.label,
                # The exercise-kind routing rule turns on this, so a mentor that
                # drilled in here rather than reading the overview must not lose it.
                "verb": c.verb,
            }
            for c in criteria
        ],
        "summaries": summary_digests,
    }


async def get_objective_material(
    *,
    course_repo: CourseRepository,
    course_run_slug: str,
    objective_slug: str,
    criterion_index: int | None = None,
) -> dict[str, Any]:
    """Return source material pointers for an objective without summary text."""
    run = await course_repo.get_run_by_slug(course_run_slug)
    if run is None:
        return {"error": "course_run_not_found", "course_run_slug": course_run_slug}
    objective = await course_repo.get_objective_by_slug(run.id, objective_slug)
    if objective is None:
        return {"error": "objective_not_found", "objective_slug": objective_slug}

    criteria = await course_repo.list_criteria_for_objective(objective.id)
    criteria_by_position = {c.position: c for c in criteria}

    target_criterion_id: int | None = None
    if criterion_index is not None:
        crit = criteria_by_position.get(criterion_index)
        if crit is None:
            return {
                "error": "criterion_not_found",
                "objective_slug": objective_slug,
                "criterion_index": criterion_index,
            }
        target_criterion_id = crit.id

    summaries = await course_repo.list_summaries_for_objective(objective.id)
    material_slugs: dict[int, str] = {}
    for summary in summaries:
        if summary.source_material_id in material_slugs:
            continue
        material = await course_repo.get_material(summary.source_material_id)
        if material is not None:
            material_slugs[summary.source_material_id] = material.slug

    pointers: list[dict[str, Any]] = []
    for summary in summaries:
        if target_criterion_id is not None and summary.criterion_id not in (None, target_criterion_id):
            continue
        pointers.append(
            {
                "criterion_position": (
                    next(
                        (c.position for c in criteria if c.id == summary.criterion_id),
                        None,
                    )
                    if summary.criterion_id is not None
                    else None
                ),
                "source_material_slug": material_slugs.get(summary.source_material_id, ""),
                "source_anchor": summary.source_anchor,
            }
        )

    return {
        "objective_slug": objective.slug,
        "criterion_index": criterion_index,
        "pointers": pointers,
    }


async def get_objective_excerpt(
    *,
    course_repo: CourseRepository,
    course_run_slug: str,
    objective_slug: str,
    criterion_index: int | None = None,
) -> dict[str, Any]:
    """Return the exact material slices indexed for an objective (or one criterion).

    Unlike ``get_material_section`` (a char-window around an anchor) this returns the
    precise, possibly-disjoint passages the indexing pipeline marked as carrying the
    objective's evidence — decoupled from the material's heading structure.
    """
    run = await course_repo.get_run_by_slug(course_run_slug)
    if run is None:
        return {"error": "course_run_not_found", "course_run_slug": course_run_slug}
    objective = await course_repo.get_objective_by_slug(run.id, objective_slug)
    if objective is None:
        return {"error": "objective_not_found", "objective_slug": objective_slug}

    criteria = await course_repo.list_criteria_for_objective(objective.id)
    position_by_criterion_id = {c.id: c.position for c in criteria}

    target_criterion_id: int | None = None
    if criterion_index is not None:
        crit = next((c for c in criteria if c.position == criterion_index), None)
        if crit is None:
            return {
                "error": "criterion_not_found",
                "objective_slug": objective_slug,
                "criterion_index": criterion_index,
            }
        target_criterion_id = crit.id

    summaries = {s.id: s for s in await course_repo.list_summaries_for_objective(objective.id)}
    spans = await course_repo.list_spans_for_objective(objective.id)

    material_cache: dict[int, Any] = {}
    excerpts: list[dict[str, Any]] = []
    for span in spans:
        summary = summaries.get(span.summary_id)
        if summary is None:
            continue
        if target_criterion_id is not None and summary.criterion_id not in (
            None, target_criterion_id
        ):
            continue
        if span.source_material_id not in material_cache:
            material_cache[span.source_material_id] = await course_repo.get_material(
                span.source_material_id
            )
        material = material_cache[span.source_material_id]
        if material is None:
            continue
        body = material.body or ""
        raw = body[span.span_start : span.span_end]
        text = _truncate_to_sentence(raw, _SECTION_EXCERPT_CAP)
        excerpts.append(
            {
                "criterion_position": (
                    position_by_criterion_id.get(summary.criterion_id)
                    if summary.criterion_id is not None
                    else None
                ),
                "source_material_slug": material.slug,
                "text": text,
                "truncated": len(text) < len(raw),
            }
        )

    return {
        "objective_slug": objective.slug,
        "criterion_index": criterion_index,
        "excerpts": excerpts,
    }


def _slugify_heading(text: str) -> str:
    """Best-effort slug used to match markdown headings to anchor strings."""
    lowered = text.strip().lower()
    cleaned = re.sub(r"[^a-z0-9\s-]", "", lowered)
    return re.sub(r"\s+", "-", cleaned).strip("-")


def _excerpt_around(body: str, position: int) -> str:
    """Return a roughly _SECTION_EXCERPT_TARGET-sized excerpt centred on ``position``."""
    half = _SECTION_EXCERPT_TARGET // 2
    start = max(0, position - half)
    end = min(len(body), position + half)
    excerpt = body[start:end]
    if len(excerpt) > _SECTION_EXCERPT_CAP:
        excerpt = excerpt[:_SECTION_EXCERPT_CAP]
    return excerpt


async def get_material_section(
    *,
    course_repo: CourseRepository,
    course_run_slug: str,
    material_slug: str,
    anchor: str,
) -> dict[str, Any]:
    """Return a 1-3 paragraph excerpt of ``material_slug`` near ``anchor``."""
    run = await course_repo.get_run_by_slug(course_run_slug)
    if run is None:
        return {"error": "course_run_not_found", "course_run_slug": course_run_slug}
    material = await course_repo.get_material_by_slug(run.id, material_slug)
    if material is None:
        return {"error": "material_not_found", "material_slug": material_slug}

    body = material.body or ""
    target_anchor = anchor.strip()
    # Heading-slug match first.
    heading_match_position: int | None = None
    for heading_match in re.finditer(r"^(#+)\s+(.+?)\s*$", body, flags=re.MULTILINE):
        if _slugify_heading(heading_match.group(2)) == _slugify_heading(target_anchor):
            heading_match_position = heading_match.start()
            break
    if heading_match_position is None:
        # Fall back to a case-insensitive literal substring search.
        idx = body.lower().find(target_anchor.lower())
        if idx == -1:
            return {
                "error": "anchor_not_found",
                "material_slug": material_slug,
                "anchor": anchor,
            }
        heading_match_position = idx

    excerpt = _excerpt_around(body, heading_match_position)
    return {
        "material_slug": material.slug,
        "anchor": anchor,
        "excerpt": excerpt,
    }


async def _released_assignment_choices(
    course_repo: CourseRepository, course_run_id: int, at: datetime
) -> str:
    """The slugs a failed lookup could have meant, so a guess recovers next call.

    Released assignments only: naming an unreleased one would leak its existence.
    """
    choices = []
    for a in await course_repo.list_assignments(course_run_id):
        visible, _ = is_window_visible(
            status=a.status, available_from=a.release_at, available_until=None,
            archived_at=a.archived_at, now=at,
        )
        if not visible:
            continue
        entry = f'`{a.slug}` ("{a.title}"'
        if a.aliases:
            entry += f"; also called {', '.join(a.aliases)}"
        choices.append(entry + ")")
    if not choices:
        return "No assignments have been released in this course run."
    return "Released assignments: " + ", ".join(choices) + "."


async def get_assignment_context(
    *,
    course_repo: CourseRepository,
    course_run_slug: str,
    assignment_slug: str,
    at: datetime,
    for_mentor: bool = False,
) -> dict[str, Any]:
    """Assignment context, date-gated.

    ``for_mentor`` adds the model solution for a *released* assignment whose
    solution is still locked, under ``mentor_only_solution`` with a note never to
    show it. Knowing the intended approach lets the mentor guide a student who is
    leading the work; what the student may see is unchanged, so ``solution_body``
    and ``withheld_content`` still report it withheld.
    """
    run = await course_repo.get_run_by_slug(course_run_slug)
    if run is None:
        raise ValueError(f"course run not found: {course_run_slug}")
    assignment = await course_repo.get_assignment_by_slug(run.id, assignment_slug)
    if assignment is None:
        raise ValueError(
            f"assignment not found: {assignment_slug}. "
            + await _released_assignment_choices(course_repo, run.id, at)
        )

    visible, reason = is_window_visible(
        status=assignment.status,
        available_from=assignment.release_at,
        available_until=None,
        archived_at=assignment.archived_at,
        now=at,
    )
    solution_visible = assignment_solution_visible(assignment.solution_visible_from, at)
    withheld: list[dict[str, Any]] = []
    payload: dict[str, Any] = {
        "id": assignment.id,
        "slug": assignment.slug,
        "title": assignment.title,
        "visible": visible,
        "visibility_reason": reason,
        "release_at": assignment.release_at,
        "due_at": assignment.due_at,
        "solution_visible_from": assignment.solution_visible_from,
        "solution_visible": solution_visible,
        "solution_locked_reason": _solution_locked_reason(assignment, at),
        "pre_due_help_policy": assignment.pre_due_help_policy,
        "post_due_help_policy": assignment.post_due_help_policy,
        "withheld_content": withheld,
    }
    # Serve the section-router digest when one exists (background compressed, task
    # wording preserved verbatim, assessed objectives linked); fall back to the raw
    # body otherwise. The digest is a representation change, not a permissions change:
    # visibility / solution gating below is identical to the verbatim path.
    prompt_digest = await course_repo.get_assignment_digest(assignment.id, "prompt")
    solution_digest = await course_repo.get_assignment_digest(assignment.id, "solution")

    if visible:
        if prompt_digest is not None:
            payload["prompt_digest"] = _digest_payload(prompt_digest)
        else:
            payload["prompt_body"] = assignment.prompt_body
    else:
        withheld.append({"field": "prompt_body", "reason": reason})

    if visible and solution_visible:
        if solution_digest is not None:
            payload["solution_digest"] = _digest_payload(solution_digest)
        else:
            payload["solution_body"] = assignment.solution_body
    else:
        payload["solution_body"] = None
        payload["solution_digest"] = None
        withheld.append(
            {
                "field": "solution_body",
                "reason": _solution_locked_reason(assignment, at) or reason,
            }
        )
        has_solution = solution_digest is not None or (assignment.solution_body or "").strip()
        if for_mentor and visible and has_solution:
            payload["mentor_only_solution"] = (
                {"digest": _digest_payload(solution_digest)}
                if solution_digest is not None
                else {"body": assignment.solution_body}
            )
            unlock = assignment.solution_visible_from or "the instructor releases it"
            payload["mentor_only_solution_note"] = (
                "The instructor's model solution, for you only. The student cannot see "
                f"it until {unlock}. Do not show, quote or paraphrase it, and do not write "
                "code that reproduces it. Use it to understand the intended approach, to "
                "recognise where the student's work diverges from it, and to choose "
                "questions that lead them there themselves."
            )
    return payload


def _digest_payload(digest: Any) -> dict[str, Any]:
    return {
        "overview": digest.overview,
        "assessed_objective_slugs": digest.assessed_objective_slugs,
        "sections": digest.sections,
    }
