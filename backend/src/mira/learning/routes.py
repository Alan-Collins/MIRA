"""Student-facing learning routes: the "My Skills" objectives view and per-student
objective opt-outs."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from ..auth.middleware import require_auth
from ..auth.models import User
from ..storage.optout_repository import student_optout_enabled
from .objectives_view import get_student_objectives_view
from .student_stats import get_exercise_progress, summarize_objective_mastery

router = APIRouter(prefix="/me")


async def _resolve_course_run_slug(app_state, user_id: str) -> str | None:
    """The course run to show: the student's evidence run, else the deployment's.

    One definition of that rule lives in
    ``LearningStateService.resolve_course_run_slugs`` — this view and the
    standalone mentor's ``<course_context>`` must not drift apart about which run
    a student is in. Returns ``None`` when no run can be resolved (a fresh
    deployment with nothing published, or several ambiguous runs)."""
    state_service = getattr(app_state, "learning_state_service", None)
    if state_service is not None:
        slugs = await state_service.resolve_course_run_slugs(user_id=user_id)
        if slugs:
            return slugs[0]
    runs = await app_state.course_repo.list_runs()
    published = [r for r in runs if r.published]
    if published:
        return published[0].slug
    if len(runs) == 1:
        return runs[0].slug
    return None


@router.get("/objectives")
async def my_objectives(
    request: Request,
    course_run_slug: str | None = None,
    current_user: User = Depends(require_auth),
) -> dict:
    app_state = request.app.state
    user_id = str(current_user.id)
    slug = course_run_slug or await _resolve_course_run_slug(app_state, user_id)
    if slug is None:
        return {"course_run": None, "optout_enabled": False, "sections": []}
    return await get_student_objectives_view(
        course_repo=app_state.course_repo,
        exercise_repo=app_state.exercise_repo,
        evidence_repo=app_state.evidence_repo,
        profile_repo=app_state.profile_repo,
        user_id=user_id,
        course_run_slug=slug,
        at=datetime.now(timezone.utc),
        optout_repo=app_state.optout_repo,
        config_repo=app_state.config_repo,
        state_repo=app_state.user_exercise_state_repo,
    )


@router.get("/stats")
async def my_stats(
    request: Request,
    course_run_slug: str | None = None,
    current_user: User = Depends(require_auth),
) -> dict:
    """Dashboard summary: completed-vs-available exercises and mastered-vs-total
    objectives. Numbers are computed from the same sources as the exercise list and
    the "My Skills" view so they match those pages."""
    app_state = request.app.state
    user_id = str(current_user.id)
    now = datetime.now(timezone.utc)

    exercises = await get_exercise_progress(
        exercise_repo=app_state.exercise_repo,
        state_repo=app_state.user_exercise_state_repo,
        user_id=user_id,
        at=now,
    )

    slug = course_run_slug or await _resolve_course_run_slug(app_state, user_id)
    if slug is None:
        objectives = {"mastered": 0, "total": 0}
    else:
        view = await get_student_objectives_view(
            course_repo=app_state.course_repo,
            exercise_repo=app_state.exercise_repo,
            evidence_repo=app_state.evidence_repo,
            profile_repo=app_state.profile_repo,
            user_id=user_id,
            course_run_slug=slug,
            at=now,
            optout_repo=app_state.optout_repo,
            config_repo=app_state.config_repo,
            state_repo=app_state.user_exercise_state_repo,
        )
        objectives = summarize_objective_mastery(view)

    return {"exercises": exercises, "objectives": objectives}


async def _require_optout_enabled(app_state) -> None:
    if not await student_optout_enabled(app_state.config_repo):
        raise HTTPException(status_code=403, detail="Objective opt-out is disabled")


@router.post("/objectives/{objective_id}/optout", status_code=204)
async def opt_out_objective(
    objective_id: int,
    request: Request,
    current_user: User = Depends(require_auth),
) -> None:
    app_state = request.app.state
    await _require_optout_enabled(app_state)
    await app_state.optout_repo.set_optout(str(current_user.id), objective_id)


@router.delete("/objectives/{objective_id}/optout", status_code=204)
async def undo_opt_out_objective(
    objective_id: int,
    request: Request,
    current_user: User = Depends(require_auth),
) -> None:
    app_state = request.app.state
    await _require_optout_enabled(app_state)
    await app_state.optout_repo.clear_optout(str(current_user.id), objective_id)


async def _module_objective_ids(app_state, module_id: int) -> list[int]:
    """Approved objective ids in a module (the scope a per-module toggle affects)."""
    course_repo = app_state.course_repo
    module = await course_repo.get_module(module_id)
    if module is None:
        return []
    objectives = await course_repo.list_objectives(module.course_run_id)
    return [
        o.id for o in objectives
        if o.module_id == module_id and o.status == "approved"
    ]


@router.post("/modules/{module_id}/optout", status_code=204)
async def opt_out_module(
    module_id: int,
    request: Request,
    current_user: User = Depends(require_auth),
) -> None:
    app_state = request.app.state
    await _require_optout_enabled(app_state)
    ids = await _module_objective_ids(app_state, module_id)
    await app_state.optout_repo.set_optouts(str(current_user.id), ids, opted_out=True)


@router.delete("/modules/{module_id}/optout", status_code=204)
async def undo_opt_out_module(
    module_id: int,
    request: Request,
    current_user: User = Depends(require_auth),
) -> None:
    app_state = request.app.state
    await _require_optout_enabled(app_state)
    ids = await _module_objective_ids(app_state, module_id)
    await app_state.optout_repo.set_optouts(str(current_user.id), ids, opted_out=False)
