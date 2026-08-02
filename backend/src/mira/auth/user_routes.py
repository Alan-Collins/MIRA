"""User management endpoints: GET /users, POST /users, POST /users/batch,
DELETE /users/{username}."""

from __future__ import annotations

import re

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from .middleware import require_role
from .models import User
from .password import hash_password
from .password_gen import generate_passphrase

router = APIRouter(prefix="/users")

# One paste of a class roster. Generous for a single course, but bounded: each
# entry costs a bcrypt hash, so an unbounded list is a cheap way for a
# compromised manager token to tie up a worker thread for minutes.
MAX_BATCH_SIZE = 200


def _username_error(value: str) -> str | None:
    """Return the reason ``value`` is unusable as a username, or None if it's fine."""
    if len(value) < 3:
        return "username must be at least 3 characters"
    if not re.fullmatch(r"[a-zA-Z0-9_]+", value):
        return "username must contain only alphanumeric characters and underscores"
    return None


class UserResponse(BaseModel):
    username: str
    role: str
    created_at: str


class CreateUserRequest(BaseModel):
    username: str
    password: str
    role: str = "user"

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        error = _username_error(v)
        if error:
            raise ValueError(error)
        return v

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v) < 12:
            raise ValueError("password must be at least 12 characters")
        return v

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        if v not in ("user", "manager"):
            raise ValueError('role must be "user" or "manager"')
        return v


@router.get("", response_model=list[UserResponse])
async def list_users(
    request: Request,
    current_user: User = Depends(require_role("manager")),
) -> list[UserResponse]:
    user_repo = request.app.state.user_repo
    records = await user_repo.list_all_users()
    return [UserResponse(username=r.username, role=r.role, created_at=r.created_at) for r in records]


@router.post("", response_model=UserResponse, status_code=201)
async def create_user(
    body: CreateUserRequest,
    request: Request,
    current_user: User = Depends(require_role("manager")),
) -> UserResponse:
    user_repo = request.app.state.user_repo
    existing = await user_repo.get_by_username(body.username)
    if existing is not None:
        raise HTTPException(status_code=409, detail="Username already taken")
    await user_repo.create_user(body.username, body.password, body.role)
    record = await user_repo.get_user_record(body.username)
    return UserResponse(username=record.username, role=record.role, created_at=record.created_at)


class BatchEntry(BaseModel):
    username: str
    preferred_name: str | None = None


class BatchCreateRequest(BaseModel):
    entries: list[BatchEntry] = Field(min_length=1, max_length=MAX_BATCH_SIZE)
    role: str = "user"

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        if v not in ("user", "manager"):
            raise ValueError('role must be "user" or "manager"')
        return v


class BatchResultItem(BaseModel):
    username: str
    status: str  # "created" | "skipped" | "invalid"
    # Present only on "created" — the generated password is shown once and is
    # unrecoverable afterwards (it is stored only as a bcrypt hash). Losing it
    # means a manager reset, not a lookup.
    password: str | None = None
    preferred_name: str | None = None
    detail: str | None = None


class BatchCreateResponse(BaseModel):
    results: list[BatchResultItem]
    created: int
    skipped: int
    invalid: int


@router.post("/batch", response_model=BatchCreateResponse)
async def create_users_batch(
    body: BatchCreateRequest,
    request: Request,
    current_user: User = Depends(require_role("manager")),
) -> BatchCreateResponse:
    """Create many accounts from a pasted roster, generating each password.

    Deliberately partial-success: a bad or already-taken line is reported per
    row rather than rejecting the roster, because the manager's next move is to
    fix those lines and re-paste the *same* list — which works, since existing
    usernames are skipped rather than erroring.
    """
    user_repo = request.app.state.user_repo
    results: list[BatchResultItem] = []

    for entry in body.entries:
        error = _username_error(entry.username)
        if error:
            results.append(
                BatchResultItem(username=entry.username, status="invalid", detail=error)
            )
            continue
        # Checked per entry rather than in one upfront query so that a duplicate
        # *within* the submission is caught too — the first occurrence creates
        # the account, the second sees it.
        if await user_repo.get_by_username(entry.username) is not None:
            results.append(
                BatchResultItem(
                    username=entry.username,
                    status="skipped",
                    detail="username already exists",
                )
            )
            continue

        password = generate_passphrase()
        hashed = await anyio.to_thread.run_sync(hash_password, password)
        created = await user_repo.create_user_prehashed(
            entry.username, hashed, body.role, entry.preferred_name
        )
        results.append(
            BatchResultItem(
                username=created.username,
                status="created",
                password=password,
                preferred_name=created.preferred_name,
            )
        )

    return BatchCreateResponse(
        results=results,
        created=sum(1 for r in results if r.status == "created"),
        skipped=sum(1 for r in results if r.status == "skipped"),
        invalid=sum(1 for r in results if r.status == "invalid"),
    )


@router.delete("/{username}", status_code=204)
async def delete_user(
    username: str,
    request: Request,
    current_user: User = Depends(require_role("manager")),
) -> None:
    if username == current_user.username:
        raise HTTPException(status_code=400, detail="Cannot delete your own account")
    user_repo = request.app.state.user_repo
    target = await user_repo.get_by_username(username)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    await user_repo.bump_token_version(target.id)
    # Collect conv_ids before deletion so we can clear in-memory state after.
    conv_ids = await user_repo.list_conv_ids_for_user(target.id)
    deleted = await user_repo.delete_user(username)
    if not deleted:
        raise HTTPException(status_code=404, detail="User not found")
    chat_service = request.app.state.chat_service
    conn_manager = request.app.state.conn_manager
    for conv_id in conv_ids:
        await conn_manager.close_conv(conv_id)
        chat_service.clear_session_state(conv_id)
