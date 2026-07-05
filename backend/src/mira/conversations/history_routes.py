"""Exercise History endpoints.

Student-facing ``GET /me/exercise-history`` (with per-session star state) and the
manager view ``GET /manager/students/{user_id}/exercise-history`` of one student's
history (no star field — the manager view never reflects a student's own stars).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.middleware import require_auth, require_role
from ..auth.models import User
from ..storage.base import ExerciseHistoryEntry

router = APIRouter()


async def _require_own_session(request: Request, conv_id: str, user: User) -> None:
    """404 if the session is missing, 403 if it isn't the caller's own."""
    session = await request.app.state.conv_repo.get_session(conv_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if session.user_id != user.id:
        raise HTTPException(status_code=403, detail="Not the owner of this conversation")


class ExerciseHistoryItem(BaseModel):
    conv_id: str
    kind: str
    title: str | None
    exercise_id: int | None
    exercise_title: str | None
    created_at: str
    last_message_at: str | None
    archived: bool
    starred: bool


class ManagerExerciseHistoryItem(BaseModel):
    """Same as the student item but without ``starred`` — the manager view must
    not reflect the student's own stars."""

    conv_id: str
    kind: str
    title: str | None
    exercise_id: int | None
    exercise_title: str | None
    created_at: str
    last_message_at: str | None
    archived: bool


@router.get("/me/exercise-history", response_model=list[ExerciseHistoryItem])
async def my_exercise_history(
    request: Request,
    current_user: User = Depends(require_auth),
) -> list[ExerciseHistoryItem]:
    repo = request.app.state.conv_repo
    entries = await repo.list_exercise_history(current_user.id)
    return [_to_student_item(e) for e in entries]


@router.get(
    "/manager/students/{user_id}/exercise-history",
    response_model=list[ManagerExerciseHistoryItem],
)
async def student_exercise_history(
    user_id: int,
    request: Request,
    current_user: User = Depends(require_role("manager")),
) -> list[ManagerExerciseHistoryItem]:
    repo = request.app.state.conv_repo
    entries = await repo.list_exercise_history(user_id)
    return [_to_manager_item(e) for e in entries]


class SelfRunCodeRequest(BaseModel):
    snapshot_index: int = Field(ge=0)


@router.get("/me/conversations/{conv_id}/evidence")
async def my_session_evidence(
    conv_id: str,
    request: Request,
    current_user: User = Depends(require_auth),
) -> dict:
    """Read-only transcript + code replay for the caller's own session.

    Returns the same payload as the manager evidence endpoint; the manager
    analytics service builds it from ``conv_id`` alone, so a self-scoped
    ownership check is all that's needed on top.
    """
    await _require_own_session(request, conv_id, current_user)
    return await request.app.state.manager_analytics_service.get_evidence(conv_id)


@router.get("/me/conversations/{conv_id}/messages")
async def my_conversation_messages(
    conv_id: str,
    request: Request,
    current_user: User = Depends(require_auth),
) -> list[dict]:
    """Read-only transcript for a conversation the caller owns.

    Used to render a popup mentor chat read-only from its parent exercise. Only
    visible chat turns are returned: ``hidden`` breadcrumbs, display-only
    ``popup_marker`` rows, and tool plumbing are excluded.
    """
    await _require_own_session(request, conv_id, current_user)
    messages = await request.app.state.conv_repo.list_messages(conv_id)
    return [
        {"role": m.role, "content": m.content, "ts": m.ts}
        for m in messages
        if not m.hidden
        and m.content_json is None
        and m.role in ("user", "assistant")
    ]


@router.post("/me/conversations/{conv_id}/run-code")
async def my_session_run_code(
    conv_id: str,
    body: SelfRunCodeRequest,
    request: Request,
    current_user: User = Depends(require_auth),
) -> dict:
    await _require_own_session(request, conv_id, current_user)
    return await request.app.state.manager_analytics_service.run_evidence_code(
        conv_id, body.snapshot_index
    )


def _to_student_item(e: ExerciseHistoryEntry) -> ExerciseHistoryItem:
    return ExerciseHistoryItem(
        conv_id=e.conv_id,
        kind=e.kind,
        title=e.title,
        exercise_id=e.exercise_id,
        exercise_title=e.exercise_title,
        created_at=e.created_at,
        last_message_at=e.last_message_at,
        archived=e.archived,
        starred=e.starred,
    )


def _to_manager_item(e: ExerciseHistoryEntry) -> ManagerExerciseHistoryItem:
    return ManagerExerciseHistoryItem(
        conv_id=e.conv_id,
        kind=e.kind,
        title=e.title,
        exercise_id=e.exercise_id,
        exercise_title=e.exercise_title,
        created_at=e.created_at,
        last_message_at=e.last_message_at,
        archived=e.archived,
    )
