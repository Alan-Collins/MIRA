"""Backend-gated mentor learning and course context helpers."""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import datetime
from typing import Any

from ..course.visibility import assignment_solution_visible, is_window_visible
from ..storage.course_repository import CourseAssignment, CourseRepository
from ..storage.evidence_repository import EvidenceRepository
from .state_service import LearningStateService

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
    visible_criteria = [c for c in criteria if c.visible_to_persona]
    visible_criterion_ids = {c.id for c in visible_criteria}
    criteria_by_id = {c.id: c for c in visible_criteria}

    summaries = await course_repo.list_summaries_for_objective(objective.id)
    # Resolve materials we touch.
    material_slugs: dict[int, str] = {}
    for summary in summaries:
        if summary.source_material_id in material_slugs:
            continue
        material = await course_repo.get_material(summary.source_material_id)
        if material is not None:
            material_slugs[summary.source_material_id] = material.slug

    visible_summaries: list[dict[str, Any]] = []
    for summary in summaries:
        if summary.criterion_id is not None and summary.criterion_id not in visible_criterion_ids:
            continue
        criterion_position = (
            criteria_by_id[summary.criterion_id].position
            if summary.criterion_id is not None
            else None
        )
        visible_summaries.append(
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
                "description": c.description,
            }
            for c in visible_criteria
        ],
        "summaries": visible_summaries,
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
    visible_criteria = [c for c in criteria if c.visible_to_persona]
    visible_criterion_ids = {c.id for c in visible_criteria}
    criteria_by_position = {c.position: c for c in visible_criteria}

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
        if summary.criterion_id is not None and summary.criterion_id not in visible_criterion_ids:
            continue
        if target_criterion_id is not None and summary.criterion_id not in (None, target_criterion_id):
            continue
        pointers.append(
            {
                "criterion_position": (
                    next(
                        (c.position for c in visible_criteria if c.id == summary.criterion_id),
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


async def get_assignment_context(
    *,
    course_repo: CourseRepository,
    course_run_slug: str,
    assignment_slug: str,
    at: datetime,
) -> dict[str, Any]:
    run = await course_repo.get_run_by_slug(course_run_slug)
    if run is None:
        raise ValueError(f"course run not found: {course_run_slug}")
    assignment = await course_repo.get_assignment_by_slug(run.id, assignment_slug)
    if assignment is None:
        raise ValueError(f"assignment not found: {assignment_slug}")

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
    if visible:
        payload["prompt_body"] = assignment.prompt_body
    else:
        withheld.append(
            {
                "field": "prompt_body",
                "reason": reason,
            }
        )
    if visible and solution_visible:
        payload["solution_body"] = assignment.solution_body
    else:
        payload["solution_body"] = None
        withheld.append(
            {
                "field": "solution_body",
                "reason": _solution_locked_reason(assignment, at) or reason,
            }
        )
    return payload
