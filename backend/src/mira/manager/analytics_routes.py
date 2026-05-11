"""Manager analytics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ..auth.middleware import require_role
from ..auth.models import User
from .analytics_service import ManagerAnalyticsService

router = APIRouter(prefix="/manager/analytics")


class EvidenceRunCodeRequest(BaseModel):
    snapshot_index: int = Field(ge=0)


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
    status: str = "active",
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_concerns(status)


@router.get("/exercises/{exercise_id}")
async def get_exercise_detail(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_exercise_detail(exercise_id)


@router.get("/students/{user_id}")
async def get_student_detail(
    user_id: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_student_detail(user_id)


@router.get("/students")
async def search_students(
    request: Request,
    query: str | None = None,
    topic: str | None = None,
    topic_state: str | None = None,
    trend: str | None = None,
    concern_status: str | None = None,
    limit: int = 20,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).search_students(
        query=query,
        topic=topic,
        topic_state=topic_state,
        trend=trend,
        concern_status=concern_status,
        limit=limit,
    )


@router.get("/topics/{topic}")
async def get_topic_detail(
    topic: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_topic_detail(topic)


@router.get("/evidence/{conv_id}")
async def get_evidence(
    conv_id: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_evidence(conv_id)


@router.post("/evidence/{conv_id}/run-code")
async def run_evidence_code(
    conv_id: str,
    body: EvidenceRunCodeRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).run_evidence_code(conv_id, body.snapshot_index)


@router.get("/evidence/{conv_id}/hidden-test-runs")
async def get_hidden_test_runs(
    conv_id: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_hidden_test_runs(conv_id)
