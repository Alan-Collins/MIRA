"""Standalone mentor HTTP endpoints."""

from __future__ import annotations

import json
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.middleware import require_auth
from ..auth.models import User
from ..exercise.routes import _clear_review_flag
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
    # Whether a session summary exists to preview in the review queue. The
    # transcript is always fetchable via ``/exercises/{exercise_id}/student-transcript.md``.
    has_summary: bool = False


class PendingSharesResponse(BaseModel):
    count: int
    items: list[PendingShareItem] = Field(default_factory=list)


class StartReviewResponse(BaseModel):
    conv_id: str


class StartReviewRequest(BaseModel):
    id: int


class ShareSummaryResponse(BaseModel):
    summary: str | None = None


def _exercise_repo(request: Request):
    return request.app.state.exercise_repo


def _state_repo(request: Request):
    return request.app.state.user_exercise_state_repo


def _shared_repo(request: Request):
    return request.app.state.shared_exercise_repo


def _conv_repo(request: Request):
    return request.app.state.conv_repo


def _profile_repo(request: Request):
    return request.app.state.profile_repo


async def _summary_for_share(request: Request, share: SharedExercise) -> str | None:
    """The session summary to preview for a share.

    Prefers the summary of the exact shared conversation; falls back to the most
    recent summary for the exercise (a share may point at an exercise with no
    conv_id, e.g. shared straight from the library).
    """
    profile = _profile_repo(request)
    if share.conv_id:
        summary = await profile.get_latest_session_summary(share.conv_id)
        if summary is not None:
            return summary
    return await profile.get_latest_session_summary_for_exercise(
        share.user_id, share.exercise_id
    )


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
    summary = await _summary_for_share(request, share)
    return PendingShareItem(
        id=share.id,
        exercise_id=share.exercise_id,
        exercise_title=_display_title_for(exercise, parent),
        topic_uid=share.topic_uid,
        topic_question=topic_question,
        conv_id=share.conv_id,
        shared_at=share.shared_at,
        has_summary=summary is not None,
    )


@router.get("/pending-shares", response_model=PendingSharesResponse)
async def get_pending_shares(
    request: Request,
    user: User = Depends(require_auth),
) -> PendingSharesResponse:
    shares = await _shared_repo(request).list_pending_for_user(user.id)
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


async def _owned_pending_share(
    request: Request, share_id: int, user_id: str
) -> SharedExercise:
    """Fetch a share the caller owns and can still act on, or raise HTTP errors.

    404 when the share is unknown; 403 when it belongs to another user; 409 when
    it was already consumed (its queue slot is gone).
    """
    share = await _shared_repo(request).get(share_id)
    if share is None:
        raise HTTPException(status_code=404, detail="Shared exercise not found")
    if share.user_id != user_id:
        raise HTTPException(status_code=403, detail="Not your shared exercise")
    if share.consumed_at is not None:
        raise HTTPException(status_code=409, detail="Shared exercise already reviewed")
    return share


@router.post("/start-review", response_model=StartReviewResponse)
async def start_review(
    body: StartReviewRequest,
    request: Request,
    user: User = Depends(require_auth),
) -> StartReviewResponse:
    """Open a mentor review scoped to a single shared exercise.

    Creates a fresh ``mentor-standalone-*`` conversation seeded with the same
    hidden ``[SHARED EXERCISE]`` marker the mentor's auto first turn keys off, so
    the mentor opens by pulling the summary and proposing the flagged topic.
    Consumes only this one share (the rest of the queue is untouched) and clears
    the exercise's "Review suggested" flag — starting a review is a deliberate
    "I've seen it" action.
    """
    share = await _owned_pending_share(request, body.id, user.id)
    marker = await _marker_for_share(request, share)
    if marker is None:
        # Exercise was deleted between share and start — nothing to review.
        raise HTTPException(status_code=409, detail="Shared exercise is no longer available")
    display_title, marker_body = marker

    conv_id = f"mentor-standalone-{secrets.token_urlsafe(16)}"
    conv_repo = _conv_repo(request)
    await conv_repo.ensure_session(conv_id, kind="mentor_standalone", user_id=user.id)
    await conv_repo.set_conversation_title(conv_id, f"Reviewing {display_title}")
    await conv_repo.append_message(conv_id, "user", marker_body, hidden=True)
    consumed = await _shared_repo(request).consume_share(body.id, user.id, conv_id)
    if consumed is None:
        # Lost a race — another request consumed it first.
        raise HTTPException(status_code=409, detail="Shared exercise already reviewed")
    await _clear_review_flag(request, share.exercise_id, user.id)
    return StartReviewResponse(conv_id=conv_id)


@router.get("/shares/{share_id}/summary", response_model=ShareSummaryResponse)
async def get_share_summary(
    share_id: int,
    request: Request,
    user: User = Depends(require_auth),
) -> ShareSummaryResponse:
    """Student-readable session summary for one of the caller's shared exercises."""
    share = await _shared_repo(request).get(share_id)
    if share is None:
        raise HTTPException(status_code=404, detail="Shared exercise not found")
    if share.user_id != user.id:
        raise HTTPException(status_code=403, detail="Not your shared exercise")
    return ShareSummaryResponse(summary=await _summary_for_share(request, share))
