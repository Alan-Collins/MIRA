"""Manager user endpoints: GET /manager/users, PATCH /manager/users/{id},
POST /manager/users/{id}/reset-password."""

from __future__ import annotations

from typing import Annotated

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.middleware import require_role
from ..auth.models import User
from ..auth.password import hash_password
from ..auth.password_gen import generate_passphrase
from ..auth.repository import MAX_PREFERRED_NAME

router = APIRouter(prefix="/manager/users")


class UserResponse(BaseModel):
    id: int
    username: str
    role: str
    preferred_name: str | None = None
    created_at: str


class ResetPasswordResponse(BaseModel):
    username: str
    # Shown once. MIRA holds no student email by design, so this hand-off — the
    # manager reading the new password to the student — is the whole recovery
    # path for a forgotten password.
    password: str


class UserPatchRequest(BaseModel):
    role: str | None = None
    preferred_name: Annotated[str | None, Field(max_length=MAX_PREFERRED_NAME)] = None


@router.get("", response_model=list[UserResponse])
async def list_users(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[UserResponse]:
    async with request.app.state.repo._conn.execute(
        "SELECT id, username, role, preferred_name, created_at FROM users ORDER BY id"
    ) as cur:
        rows = await cur.fetchall()
    return [
        UserResponse(id=r[0], username=r[1], role=r[2], preferred_name=r[3], created_at=r[4])
        for r in rows
    ]


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    body: UserPatchRequest,
    request: Request,
    current_user: User = Depends(require_role("manager")),
) -> UserResponse:
    user_repo = request.app.state.user_repo
    async with request.app.state.repo._conn.execute(
        "SELECT id, username, role, preferred_name, created_at FROM users WHERE id = ?", (user_id,)
    ) as cur:
        row = await cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="User not found")
    if body.role is not None:
        if body.role not in ("user", "manager"):
            raise HTTPException(status_code=422, detail='role must be "user" or "manager"')
        if row[0] == current_user.id:
            raise HTTPException(status_code=400, detail="Cannot change your own role")
        await user_repo.update_role(user_id, body.role)
        await user_repo.bump_token_version(user_id)
    if "preferred_name" in body.model_fields_set:
        name = body.preferred_name.strip() if body.preferred_name else None
        await user_repo.update_preferred_name(user_id, name)
    async with request.app.state.repo._conn.execute(
        "SELECT id, username, role, preferred_name, created_at FROM users WHERE id = ?", (user_id,)
    ) as cur:
        updated = await cur.fetchone()
    return UserResponse(
        id=updated[0], username=updated[1], role=updated[2],
        preferred_name=updated[3], created_at=updated[4],
    )


@router.post("/{user_id}/reset-password", response_model=ResetPasswordResponse)
async def reset_password(
    user_id: int,
    request: Request,
    current_user: User = Depends(require_role("manager")),
) -> ResetPasswordResponse:
    """Issue a fresh generated password for a student who has lost theirs."""
    user_repo = request.app.state.user_repo
    async with request.app.state.repo._conn.execute(
        "SELECT username, hashed_password FROM users WHERE id = ?", (user_id,)
    ) as cur:
        row = await cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="User not found")
    username, hashed = row
    if user_id == current_user.id:
        # Not a safety rail so much as a correctness one: this bumps
        # token_version, so resetting yourself here would log you straight out
        # mid-roster. Managers change their own password via /auth/change-password.
        raise HTTPException(
            status_code=400,
            detail="Use Settings → change password to change your own password",
        )
    if not hashed:
        # An LTI account authenticates through Canvas and has no MIRA password.
        # Setting one would quietly create a way around the Canvas login.
        raise HTTPException(
            status_code=400,
            detail="Password login is not enabled for this account (Canvas/LTI)",
        )

    password = generate_passphrase()
    new_hashed = await anyio.to_thread.run_sync(hash_password, password)
    await user_repo.update_password(user_id, new_hashed)
    # Revoke live sessions: a browser left logged in on a shared lab machine
    # must not outlive the reset.
    await user_repo.bump_token_version(user_id)
    return ResetPasswordResponse(username=username, password=password)
