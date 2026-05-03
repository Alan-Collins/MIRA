"""Manager user endpoints: GET /manager/users, PATCH /manager/users/{id}."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..auth.middleware import require_role
from ..auth.models import User

router = APIRouter(prefix="/manager/users")


class UserResponse(BaseModel):
    id: int
    username: str
    role: str
    preferred_name: str | None = None
    created_at: str


class UserPatchRequest(BaseModel):
    role: str | None = None
    preferred_name: str | None = None


class ProfileResponse(BaseModel):
    profile_text: str | None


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


@router.get("/{user_id}/profile", response_model=ProfileResponse)
async def get_user_profile(
    user_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ProfileResponse:
    profile_text = await request.app.state.profile_repo.get_profile(str(user_id), "unified")
    return ProfileResponse(profile_text=profile_text)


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
