"""Backend-gated mentor learning and course context helpers."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any

from ..course.visibility import assignment_solution_visible, is_window_visible
from ..storage.course_repository import CourseAssignment, CourseRepository
from ..storage.evidence_repository import EvidenceRepository
from .state_service import LearningStateService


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
    visible_materials = [
        asdict(item.record) for item in preview.materials if item.visible
    ]
    visible_assignments = []
    withheld: list[dict[str, Any]] = []
    for item in preview.assignments:
        assignment = item.record
        if not item.visible:
            withheld.append(
                {
                    "kind": "assignment",
                    "slug": assignment.slug,
                    "title": assignment.title,
                    "reason": item.reason,
                    "withheld_fields": ["prompt_body", "solution_body"],
                }
            )
            continue
        visible_assignments.append(
            {
                "id": assignment.id,
                "slug": assignment.slug,
                "title": assignment.title,
                "prompt_body": assignment.prompt_body,
                "due_at": assignment.due_at,
                "pre_due_help_policy": assignment.pre_due_help_policy,
                "post_due_help_policy": assignment.post_due_help_policy,
                "solution_visible": assignment_solution_visible(
                    assignment.solution_visible_from,
                    at,
                ),
                "solution_locked_reason": _solution_locked_reason(assignment, at),
            }
        )
    for item in preview.materials:
        if not item.visible:
            withheld.append(
                {
                    "kind": "material",
                    "slug": item.record.slug,
                    "title": item.record.title,
                    "reason": item.reason,
                    "withheld_fields": ["body"],
                }
            )
    return {
        "run": asdict(run),
        "at": at.isoformat(),
        "materials": visible_materials,
        "assignments": visible_assignments,
        "withheld_content": withheld,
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
