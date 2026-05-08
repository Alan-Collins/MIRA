"""Manager analytics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..auth.middleware import require_role
from ..auth.models import User
from .analytics_service import ManagerAnalyticsService

router = APIRouter(prefix="/manager/analytics")


def _service(request: Request) -> ManagerAnalyticsService:
    return request.app.state.manager_analytics_service


@router.get("/overview")
async def get_overview(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_overview()


@router.get("/concerns")
async def get_concerns(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_concerns()


@router.get("/exercises/{exercise_id}")
async def get_exercise_detail(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_exercise_detail(exercise_id)


@router.get("/students/{user_id}")
async def get_student_detail(
    user_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_student_detail(str(user_id))


@router.get("/evidence/{conv_id}")
async def get_evidence(
    conv_id: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_evidence(conv_id)
