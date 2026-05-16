"""Manager endpoints for student issue reports."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..auth.middleware import require_role
from ..auth.models import User
from ..storage.issue_report_repository import IssueReport

router = APIRouter(prefix="/manager/issue-reports")


class IssueReadRequest(BaseModel):
    read: bool


def _payload(report: IssueReport) -> dict:
    return {
        "id": report.id,
        "user_id": report.user_id,
        "username": report.username or report.user_id,
        "exercise_id": report.exercise_id,
        "exercise_title": report.exercise_title,
        "conv_id": report.conv_id,
        "topic_uid": report.topic_uid,
        "title": report.title,
        "description": report.description,
        "read_at": report.read_at,
        "created_at": report.created_at,
    }


@router.get("")
async def list_issue_reports(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict]:
    reports = await request.app.state.issue_report_repo.list_reports()
    return [_payload(report) for report in reports]


@router.get("/unread-count")
async def unread_count(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return {"unread_count": await request.app.state.issue_report_repo.count_unread()}


@router.patch("/{report_id}")
async def mark_issue_report_read(
    report_id: int,
    body: IssueReadRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    report = await request.app.state.issue_report_repo.set_read(report_id, read=body.read)
    if report is None:
        raise HTTPException(status_code=404, detail="Issue report not found")
    return _payload(report)
