"""Conversation list, create, and title-update endpoints."""

from __future__ import annotations

import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..auth.middleware import require_auth
from ..auth.models import User

router = APIRouter(prefix="/conversations")

# Maps frontend-facing kind names to (session_kind, conv_id_prefix)
_KIND_MAP: dict[str, tuple[str, str]] = {
    "ta_office_hours": ("student", "office_hours"),
    "pair_coding": ("pair_coder", "pair"),
    "broken_code": ("broken_code", "broken-code"),
    "mentor_standalone": ("mentor_standalone", "mentor-standalone"),
    "mentor": ("mentor", "mentor"),
    "manager_assistant": ("manager_assistant", "manager-assistant"),
    "testout": ("testout", "testout"),
}


class CreateConversationRequest(BaseModel):
    kind: Literal[
        "ta_office_hours",
        "pair_coding",
        "broken_code",
        "mentor_standalone",
        "mentor",
        "manager_assistant",
        "testout",
    ]
    parent_conv_id: str | None = None
    # For ``testout`` sessions: the objective (course_objectives.id) being assessed.
    testout_objective_id: int | None = None


class CreateConversationResponse(BaseModel):
    conv_id: str


def _is_manager_assistant_conv_id(conv_id: str) -> bool:
    return conv_id.startswith("manager-assistant")


def _require_manager_for_manager_assistant(*, kind: str | None = None, conv_id: str | None = None, user: User) -> None:
    needs_manager = kind == "manager_assistant" or (
        conv_id is not None and _is_manager_assistant_conv_id(conv_id)
    )
    if needs_manager and user.role != "manager":
        raise HTTPException(status_code=403, detail="Insufficient permissions")


@router.post("", response_model=CreateConversationResponse)
async def create_conversation(
    body: CreateConversationRequest,
    request: Request,
    current_user: User = Depends(require_auth),
) -> CreateConversationResponse:
    _require_manager_for_manager_assistant(kind=body.kind, user=current_user)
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
    _require_manager_for_manager_assistant(kind=kind, user=current_user)
    repo = request.app.state.conv_repo
    items = await repo.list_conversations(kind=kind, user_id=current_user.id)
    return [
        ConversationMetaResponse(
            conv_id=item.conv_id,
            title=item.title,
            created_at=item.created_at,
            last_message_at=item.last_message_at,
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


@router.delete("/{conv_id}", status_code=204)
async def delete_conversation(
    conv_id: str,
    request: Request,
    current_user: User = Depends(require_auth),
) -> None:
    _require_manager_for_manager_assistant(conv_id=conv_id, user=current_user)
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
    _require_manager_for_manager_assistant(conv_id=conv_id, user=current_user)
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
