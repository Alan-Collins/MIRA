"""Student-facing objectives view: the same started, non-excluded objectives the
mentor sees, but grouped into collapsible module sections (newest-available first)
and annotated with a ``can_test_out`` flag. Mastery/success criteria are never
exposed here — that is the assessor's hidden rubric (see the test-out design)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..storage.course_repository import CourseRepository
from ..storage.evidence_repository import EvidenceRepository
from ..storage.exercise_repository import ExerciseRepository
from ..storage.optout_repository import student_optout_enabled
from ..storage.profile_repository import ProfileRepository
from .mentor_tools import ObjectiveEntry, _OVERVIEW_STATE_RANK, build_objective_entries

# Already-mastered objectives can't be tested out of; everything else can.
_TEST_OUT_BLOCKED_STATES = {"mastered"}


def _objective_sort_key(entry: ObjectiveEntry) -> tuple[int, int, str]:
    return (
        _OVERVIEW_STATE_RANK.get(entry.student_state, 3),
        0 if any(not t["student_completed"] for t in entry.targeting_exercises) else 1,
        entry.objective.slug,
    )


def _render_entry(entry: ObjectiveEntry) -> dict[str, Any]:
    payload = entry.render()
    # The objective's DB id (needed to launch a test-out) is not the rubric, so
    # it is safe to expose; the success/mastery criteria are still withheld.
    payload["objective_id"] = entry.objective.id
    payload["can_test_out"] = entry.student_state not in _TEST_OUT_BLOCKED_STATES
    # Code language for a coded test-out (None → the UI defaults and lets the
    # student switch). Derived from the objective's targeting exercises.
    payload["language"] = entry.language
    payload["opted_out"] = entry.opted_out
    # Per-criterion breakdown: labels + states, never the rubric descriptions
    # (the assessor's hidden checklist).
    payload["criteria"] = entry.criteria_payload()
    return payload


async def get_student_objectives_view(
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
    state_repo: Any | None = None,
) -> dict[str, Any]:
    """Objectives grouped into module sections for the student's "My Skills" view.

    Sections are ordered most-recently-available first (modules by ``starts_at``
    descending; undated modules after dated ones; the module-less "General" section
    last). Within a section, objectives keep the mentor recommendation order (active
    gaps first, mastered last). Opted-out objectives stay visible but marked (so the
    student can reverse them); ``optout_enabled`` reflects the manager setting.
    """
    run = await course_repo.get_run_by_slug(course_run_slug)
    if run is None:
        return {"error": "course_run_not_found", "course_run_slug": course_run_slug}

    optout_enabled = await student_optout_enabled(config_repo)
    opted_out_ids: set[int] = set()
    if optout_enabled and optout_repo is not None:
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
        state_repo=state_repo,
    )
    modules ={m.id: m for m in await course_repo.list_modules(run.id)}
    sections = {s.id: s for s in await course_repo.list_sections(run.id)}

    grouped: dict[int | None, list[ObjectiveEntry]] = {}
    for entry in entries:
        grouped.setdefault(entry.module_id, []).append(entry)

    def _module_sort_key(module_id: int | None) -> tuple[int, str, int]:
        # General (no module) last; undated modules after dated; dated newest first.
        if module_id is None:
            return (2, "", 0)
        module = modules.get(module_id)
        starts_at = module.starts_at if module is not None else None
        position = -(module.position if module is not None else 0)
        if not starts_at:
            return (1, "", position)
        # Invert the timestamp so a later start sorts earlier (newest first).
        return (0, _descending_iso(starts_at), position)

    # Build the per-module groups (the previous "sections" shape), then nest them
    # under their true Section (group of modules). A module always has a section, so
    # module-less objectives (should not occur — objectives are module-required) and
    # any section-less module fall into a trailing "General" section.
    module_groups: list[tuple[int | None, dict[str, Any]]] = []
    for module_id in sorted(grouped, key=_module_sort_key):
        module = modules.get(module_id) if module_id is not None else None
        objectives = sorted(grouped[module_id], key=_objective_sort_key)
        module_groups.append(
            (
                module.section_id if module is not None else None,
                {
                    "module": (
                        {"id": module.id, "slug": module.slug, "title": module.title}
                        if module is not None
                        else None
                    ),
                    "objectives": [_render_entry(e) for e in objectives],
                },
            )
        )

    grouped_by_section: dict[int | None, list[dict[str, Any]]] = {}
    for section_id, module_group in module_groups:
        grouped_by_section.setdefault(section_id, []).append(module_group)

    def _section_sort_key(section_id: int | None) -> tuple[int, int, str]:
        if section_id is None:
            return (1, 0, "")
        section = sections.get(section_id)
        return (0, section.position if section is not None else 0,
                section.slug if section is not None else "")

    section_views: list[dict[str, Any]] = []
    for section_id in sorted(grouped_by_section, key=_section_sort_key):
        section = sections.get(section_id) if section_id is not None else None
        section_views.append(
            {
                "section": (
                    {"id": section.id, "slug": section.slug, "title": section.title}
                    if section is not None
                    else None
                ),
                "modules": grouped_by_section[section_id],
            }
        )

    return {
        "course_run": {"slug": run.slug, "title": run.title},
        "optout_enabled": optout_enabled,
        "sections": section_views,
    }


def _descending_iso(iso: str) -> str:
    """A string that sorts ascending in reverse-chronological order.

    ISO-8601 timestamps sort lexicographically by time; complementing each digit
    flips that to newest-first without parsing into a datetime.
    """
    table = str.maketrans("0123456789", "9876543210")
    return iso.translate(table)
