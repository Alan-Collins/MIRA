"""Student-facing learning routes: the "My Skills" objectives view."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request

from ..auth.middleware import require_auth
from ..auth.models import User
from .objectives_view import get_student_objectives_view

router = APIRouter(prefix="/me")


async def _resolve_course_run_slug(app_state, user_id: str) -> str | None:
    """Pick the course run to show: the student's evidence run, else a published
    run, else the sole run if there is exactly one. Returns ``None`` when no run
    can be resolved (e.g. a fresh deployment with nothing published)."""
    state_service = getattr(app_state, "learning_state_service", None)
    if state_service is not None:
        slugs = await state_service.student_course_run_slugs(user_id=user_id)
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
        return {"course_run": None, "modules": []}
    return await get_student_objectives_view(
        course_repo=app_state.course_repo,
        exercise_repo=app_state.exercise_repo,
        evidence_repo=app_state.evidence_repo,
        profile_repo=app_state.profile_repo,
        user_id=user_id,
        course_run_slug=slug,
        at=datetime.now(timezone.utc),
    )
