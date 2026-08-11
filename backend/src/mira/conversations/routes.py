"""Conversation list, create, and title-update endpoints."""

from __future__ import annotations

import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.middleware import require_auth
from ..auth.models import User

router = APIRouter(prefix="/conversations")

# Maps frontend-facing kind names to (session_kind, conv_id_prefix)
_KIND_MAP: dict[str, tuple[str, str]] = {
    "ta_office_hours": ("student", "office_hours"),
    "pair_coding": ("pair_coder", "pair"),
    "broken_code": ("broken_code", "broken-code"),
    "predict_run": ("predict_run", "predict-run"),
    "ai_assisted_dev": ("ai_assisted_dev", "aidev"),
    "mentor_standalone": ("mentor_standalone", "mentor-standalone"),
    "mentor": ("mentor", "mentor"),
    "testout": ("testout", "testout"),
    "playground": ("playground", "playground"),
}


class CreateConversationRequest(BaseModel):
    # Must stay in step with ``_KIND_MAP`` — a kind missing here is rejected with a
    # 422 before the handler runs, however well-wired the rest of its session is.
    # ``test_conversation_create.py`` pins the two together.
    kind: Literal[
        "ta_office_hours",
        "pair_coding",
        "broken_code",
        "predict_run",
        "ai_assisted_dev",
        "mentor_standalone",
        "mentor",
        "testout",
        "playground",
    ]
    parent_conv_id: str | None = None
    # For ``testout`` sessions: the objective (course_objectives.id) being assessed.
    testout_objective_id: int | None = None


class CreateConversationResponse(BaseModel):
    conv_id: str


@router.post("", response_model=CreateConversationResponse)
async def create_conversation(
    body: CreateConversationRequest,
    request: Request,
    current_user: User = Depends(require_auth),
) -> CreateConversationResponse:
    session_kind, prefix = _KIND_MAP[body.kind]
    conv_id = f"{prefix}-{secrets.token_urlsafe(16)}"
    repo = request.app.state.conv_repo
    await repo.ensure_session(
        conv_id,
        kind=session_kind,
        parent_conv_id=body.parent_conv_id,
        user_id=current_user.id,
    )
    if body.kind == "testout" and body.testout_objective_id is not None:
        await repo.set_session_testout_objective(conv_id, body.testout_objective_id)
    return CreateConversationResponse(conv_id=conv_id)


class ConversationMetaResponse(BaseModel):
    conv_id: str
    title: str | None
    created_at: str
    last_message_at: str | None
    starred: bool = False


class PatchTitleRequest(BaseModel):
    title: str


class PatchTitleResponse(BaseModel):
    conv_id: str
    title: str


@router.get("", response_model=list[ConversationMetaResponse])
async def list_conversations(
    kind: str,
    request: Request,
    current_user: User = Depends(require_auth),
) -> list[ConversationMetaResponse]:
    repo = request.app.state.conv_repo
    items = await repo.list_conversations(kind=kind, user_id=current_user.id)
    return [
        ConversationMetaResponse(
            conv_id=item.conv_id,
            title=item.title,
            created_at=item.created_at,
            last_message_at=item.last_message_at,
            starred=item.starred,
        )
        for item in items
    ]


class StarRequest(BaseModel):
    starred: bool


class StarResponse(BaseModel):
    conv_id: str
    starred: bool


@router.put("/{conv_id}/starred", response_model=StarResponse)
async def set_conversation_starred(
    conv_id: str,
    body: StarRequest,
    request: Request,
    current_user: User = Depends(require_auth),
) -> StarResponse:
    repo = request.app.state.conv_repo
    try:
        found = await repo.set_session_starred(conv_id, current_user.id, body.starred)
    except PermissionError:
        raise HTTPException(status_code=403, detail="Not the owner of this conversation")
    if not found:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return StarResponse(conv_id=conv_id, starred=body.starred)


class ConversationIssueReportRequest(BaseModel):
    title: Annotated[str, Field(max_length=200)]
    description: Annotated[str | None, Field(max_length=4000)] = None


@router.post("/{conv_id}/issue-reports", status_code=201)
async def create_conversation_issue_report(
    conv_id: str,
    body: ConversationIssueReportRequest,
    request: Request,
    current_user: User = Depends(require_auth),
) -> dict:
    """File an issue report scoped to a conversation the caller owns.

    Unlike the exercise-scoped route, this path covers conversations that have no
    exercise (e.g. mentor chats): ``exercise_id`` is taken from the session (NULL
    for mentor conversations). The manager inbox reads both.
    """
    repo = request.app.state.conv_repo
    session = await repo.get_session(conv_id)
    if session is None or session.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    title = body.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Issue title is required")
    description = (
        body.description.strip() if body.description and body.description.strip() else None
    )
    report = await request.app.state.issue_report_repo.create(
        user_id=current_user.id,
        exercise_id=session.exercise_id,
        conv_id=conv_id,
        topic_uid=session.topic_uid,
        title=title,
        description=description,
    )
    return {
        "id": report.id,
        "conv_id": report.conv_id,
        "exercise_id": report.exercise_id,
        "title": report.title,
    }


@router.delete("/{conv_id}", status_code=204)
async def delete_conversation(
    conv_id: str,
    request: Request,
    current_user: User = Depends(require_auth),
) -> None:
    repo = request.app.state.conv_repo
    try:
        found = await repo.archive_conversation(
            conv_id=conv_id, user_id=current_user.id
        )
    except PermissionError:
        raise HTTPException(status_code=403, detail="Not the owner of this conversation")
    if not found:
        raise HTTPException(status_code=404, detail="Conversation not found")


@router.patch("/{conv_id}", response_model=PatchTitleResponse)
async def update_conversation_title(
    conv_id: str,
    body: PatchTitleRequest,
    request: Request,
    current_user: User = Depends(require_auth),
) -> PatchTitleResponse:
    repo = request.app.state.conv_repo
    try:
        updated = await repo.update_conversation_title(
            conv_id=conv_id, title=body.title, user_id=current_user.id
        )
    except PermissionError:
        raise HTTPException(status_code=403, detail="Not the owner of this conversation")
    if not updated:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return PatchTitleResponse(conv_id=conv_id, title=body.title)
