"""Auth HTTP endpoints: POST /auth/login, GET /auth/me, POST /auth/change-password."""

from __future__ import annotations

import math
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator

from ..rate_limit import limiter
from ..storage.config_repository import MENTOR_PERSONALITIES
from .backoff import get_retry_after, record_failure, record_success
from .middleware import require_auth
from .models import User
from .password import hash_password, verify_password
from .repository import MAX_PREFERRED_NAME
from .tokens import create_access_token, refresh_access_token
from .ws_tickets import issue_ticket

_bearer = HTTPBearer(auto_error=False)

router = APIRouter(prefix="/auth")


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: str
    role: str


class MeResponse(BaseModel):
    username: str
    role: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def new_password_min_length(cls, v: str) -> str:
        if len(v) < 12:
            raise ValueError("Password must be at least 12 characters")
        return v


class UpdateProfileRequest(BaseModel):
    # Rejected at the edge rather than truncated downstream: the repository
    # clamps to the same bound, but a silent truncation gives the student no
    # sign their name was altered.
    preferred_name: Annotated[str | None, Field(max_length=MAX_PREFERRED_NAME)] = None
    mentor_personality: str | None = None

    @field_validator("mentor_personality")
    @classmethod
    def known_personality(cls, v: str | None) -> str | None:
        if v is not None and v not in MENTOR_PERSONALITIES:
            raise ValueError(f"Unknown mentor personality: {v}")
        return v


class MeDetailResponse(BaseModel):
    username: str
    role: str
    preferred_name: str | None = None
    mentor_personality: str | None = None


@router.post("/login", response_model=LoginResponse)
@limiter.limit("10/minute")
async def login(body: LoginRequest, request: Request) -> LoginResponse:
    retry_after = get_retry_after(body.username)
    if retry_after > 0:
        raise HTTPException(
            status_code=429,
            detail="Too many failed login attempts",
            headers={"Retry-After": str(math.ceil(retry_after))},
        )

    user_repo = request.app.state.user_repo
    user = await user_repo.authenticate(body.username, body.password)
    if user is None:
        record_failure(body.username)
        raise HTTPException(status_code=401, detail="Invalid credentials")

    record_success(body.username)
    token = create_access_token(user)
    return LoginResponse(token=token, role=user.role)


@router.post("/refresh", response_model=LoginResponse)
async def refresh(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> LoginResponse:
    """Slide the session forward: exchange a still-valid token for a fresh one whose
    idle window restarts but whose absolute cap is unchanged. Returns 401 once the
    idle window has lapsed or the absolute cap is reached, so the client routes to
    login instead of continuing to fail."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user_repo = request.app.state.user_repo
    result = await refresh_access_token(credentials.credentials, user_repo)
    if result is None:
        raise HTTPException(status_code=401, detail="Session expired")
    token, user = result
    return LoginResponse(token=token, role=user.role)


@router.get("/me", response_model=MeDetailResponse)
async def me(request: Request, current_user: User = Depends(require_auth)) -> MeDetailResponse:
    user_repo = request.app.state.user_repo
    fresh = await user_repo.get_by_username(current_user.username)
    if fresh is None:
        raise HTTPException(status_code=404, detail="User not found")
    return MeDetailResponse(
        username=fresh.username,
        role=fresh.role,
        preferred_name=fresh.preferred_name,
        mentor_personality=await user_repo.get_mentor_personality(fresh.id),
    )


@router.patch("/me", response_model=MeDetailResponse)
async def update_me(
    body: UpdateProfileRequest,
    request: Request,
    current_user: User = Depends(require_auth),
) -> MeDetailResponse:
    user_repo = request.app.state.user_repo
    if body.preferred_name is not None:
        name = body.preferred_name.strip() or None
        await user_repo.update_preferred_name(current_user.id, name)
    if body.mentor_personality is not None:
        await user_repo.update_mentor_personality(
            current_user.id, body.mentor_personality
        )
    updated = await user_repo.get_by_username(current_user.username)
    return MeDetailResponse(
        username=updated.username,
        role=updated.role,
        preferred_name=updated.preferred_name,
        mentor_personality=await user_repo.get_mentor_personality(updated.id),
    )


@router.post("/change-password")
async def change_password(
    body: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(require_auth),
) -> dict:
    user_repo = request.app.state.user_repo
    result = await user_repo.get_by_username_with_hash(current_user.username)
    if result is None:
        raise HTTPException(status_code=401, detail="User not found")
    _, hashed = result
    if not hashed:
        raise HTTPException(
            status_code=400,
            detail="Password login is not enabled for this account",
        )
    if not verify_password(body.current_password, hashed):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    new_hashed = hash_password(body.new_password)
    await user_repo.update_password(current_user.id, new_hashed)
    await user_repo.bump_token_version(current_user.id)
    return {"message": "Password changed successfully"}


class WsTicketResponse(BaseModel):
    ticket: str


@router.post("/ws-ticket", response_model=WsTicketResponse)
async def create_ws_ticket(
    current_user: User = Depends(require_auth),
) -> WsTicketResponse:
    """Exchange a valid JWT (Authorization header) for a short-lived, single-use
    WebSocket ticket. The ticket — not the JWT — is what appears in the ``/ws``
    URL, keeping the token out of access logs and browser history."""
    return WsTicketResponse(ticket=issue_ticket(current_user))


class PipelineStatusResponse(BaseModel):
    is_running: bool
    # Sessions queued for a *deferred* (batch) summary. Unlike is_running, this
    # is not a reason to block the mentor — a batch window runs to hours, so the
    # UI warns that the mentor may not yet see those sessions and lets the
    # student proceed.
    awaiting_summary: int = 0


@router.get("/me/pipeline-status", response_model=PipelineStatusResponse)
async def pipeline_status(
    request: Request,
    current_user: User = Depends(require_auth),
) -> PipelineStatusResponse:
    repo = request.app.state.repo
    is_running = await repo.get_user_running_pipeline(current_user.id)
    awaiting = await repo.count_user_sessions_awaiting_summary(current_user.id)
    return PipelineStatusResponse(is_running=is_running, awaiting_summary=awaiting)


class PendingSummaryItem(BaseModel):
    """One session still awaiting a deferred summary.

    Identified by exercise title where there is one: a student recognises the
    exercise they did, whereas ``conv_id`` is an internal routing key. It is
    still returned so the row can offer "copy session ID" for support, matching
    the exercise-history view.
    """

    conv_id: str
    kind: str
    exercise_title: str | None
    ended_at: str | None


@router.get("/me/pending-summaries", response_model=list[PendingSummaryItem])
async def pending_summaries(
    request: Request,
    current_user: User = Depends(require_auth),
) -> list[PendingSummaryItem]:
    """This student's sessions queued for a batched summary, newest first."""
    repo = request.app.state.repo
    rows = await repo.list_user_sessions_awaiting_summary(current_user.id)
    return [
        PendingSummaryItem(
            conv_id=conv_id, kind=kind, exercise_title=exercise_title, ended_at=ended_at
        )
        for conv_id, kind, exercise_title, ended_at in rows
    ]


@router.post("/logout")
async def logout(
    request: Request,
    current_user: User = Depends(require_auth),
) -> dict:
    user_repo = request.app.state.user_repo
    await user_repo.bump_token_version(current_user.id)
    return {"detail": "Logged out successfully"}
