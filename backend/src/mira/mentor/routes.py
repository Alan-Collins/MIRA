"""Standalone mentor HTTP endpoints."""

from __future__ import annotations

import json
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.middleware import require_auth
from ..auth.models import User
from ..storage.exercise_repository import Exercise
from ..storage.shared_exercise_repository import SharedExercise
from ..storage.user_exercise_state_repository import UserExerciseState

router = APIRouter(prefix="/mentor")


class PendingShareItem(BaseModel):
    id: int
    exercise_id: int
    exercise_title: str
    topic_uid: str | None = None
    topic_question: str | None = None
    conv_id: str | None = None
    shared_at: str


class PendingSharesResponse(BaseModel):
    count: int
    items: list[PendingShareItem] = Field(default_factory=list)


class StartSharedDiscussionResponse(BaseModel):
    conv_id: str


def _exercise_repo(request: Request):
    return request.app.state.exercise_repo


def _state_repo(request: Request):
    return request.app.state.user_exercise_state_repo


def _shared_repo(request: Request):
    return request.app.state.shared_exercise_repo


def _conv_repo(request: Request):
    return request.app.state.conv_repo


def _display_title_for(exercise: Exercise, parent: UserExerciseState | None) -> str:
    value = parent.display_title if parent is not None else None
    return value.strip() if value and value.strip() else exercise.title


def _topic_labels(exercise: Exercise) -> dict[str, str]:
    try:
        raw = json.loads(exercise.ta_topics_json or "[]")
    except json.JSONDecodeError:
        return {}
    if not isinstance(raw, list):
        return {}
    labels: dict[str, str] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        uid = item.get("uid")
        question = item.get("question")
        if isinstance(uid, str) and isinstance(question, str):
            labels[uid] = question
    return labels


async def _share_item(
    request: Request,
    share: SharedExercise,
) -> PendingShareItem | None:
    exercise = await _exercise_repo(request).get(share.exercise_id)
    if exercise is None:
        return None
    state_rows = await _state_repo(request).list_states_for_exercise(
        share.user_id, share.exercise_id
    )
    parent = next((row for row in state_rows if row.topic_uid == ""), None)
    topic_question = (
        _topic_labels(exercise).get(share.topic_uid)
        if share.topic_uid is not None
        else None
    )
    return PendingShareItem(
        id=share.id,
        exercise_id=share.exercise_id,
        exercise_title=_display_title_for(exercise, parent),
        topic_uid=share.topic_uid,
        topic_question=topic_question,
        conv_id=share.conv_id,
        shared_at=share.shared_at,
    )


@router.get("/pending-shares", response_model=PendingSharesResponse)
async def get_pending_shares(
    request: Request,
    user: User = Depends(require_auth),
) -> PendingSharesResponse:
    shares = await _shared_repo(request).list_pending_for_user(user.username)
    items = [
        item
        for share in shares
        if (item := await _share_item(request, share)) is not None
    ]
    return PendingSharesResponse(count=len(items), items=items)


async def _marker_for_share(request: Request, share: SharedExercise) -> tuple[str, str] | None:
    exercise = await _exercise_repo(request).get(share.exercise_id)
    if exercise is None:
        return None
    state_rows = await _state_repo(request).list_states_for_exercise(
        share.user_id, share.exercise_id
    )
    parent = next((row for row in state_rows if row.topic_uid == ""), None)
    display_title = _display_title_for(exercise, parent)
    lines = [
        "[SHARED EXERCISE]",
        f"The student would like help with: {display_title}",
        f"Kind: {exercise.kind}",
        f"Exercise ID: {exercise.id}",
    ]
    if share.topic_uid is not None:
        topic = _topic_labels(exercise).get(share.topic_uid)
        if topic:
            lines.append(f"Topic: {topic}")
    if share.conv_id:
        lines.append(f"Related conversation: {share.conv_id}")
    return display_title, "\n".join(lines)


def _conversation_title(titles: list[str]) -> str:
    if len(titles) == 1:
        return f"Discussing {titles[0]}"
    return f"Discussing {titles[0]} + {len(titles) - 1} more"


@router.post("/start-shared-discussion", response_model=StartSharedDiscussionResponse)
async def start_shared_discussion(
    request: Request,
    user: User = Depends(require_auth),
) -> StartSharedDiscussionResponse:
    shares = await _shared_repo(request).list_pending_for_user(user.username)
    if not shares:
        raise HTTPException(status_code=409, detail="No shared exercises are pending")

    rendered = [
        marker
        for share in shares
        if (marker := await _marker_for_share(request, share)) is not None
    ]
    if not rendered:
        raise HTTPException(status_code=409, detail="No shared exercises are pending")

    conv_id = f"mentor-standalone-{secrets.token_urlsafe(16)}"
    conv_repo = _conv_repo(request)
    await conv_repo.ensure_session(conv_id, kind="mentor_standalone", user_id=user.username)
    titles = [title for title, _marker in rendered]
    await conv_repo.set_conversation_title(conv_id, _conversation_title(titles))
    marker_body = "\n\n".join(marker for _title, marker in rendered)
    await conv_repo.append_message(conv_id, "user", marker_body, hidden=True)
    await _shared_repo(request).consume_pending_for_user(user.username, conv_id)
    return StartSharedDiscussionResponse(conv_id=conv_id)
