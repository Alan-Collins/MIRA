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
    created_at: str


class RolePatchRequest(BaseModel):
    role: str


class ProfileResponse(BaseModel):
    profile_text: str | None


@router.get("", response_model=list[UserResponse])
async def list_users(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[UserResponse]:
    async with request.app.state.repo._conn.execute(
        "SELECT id, username, role, created_at FROM users ORDER BY id"
    ) as cur:
        rows = await cur.fetchall()
    return [UserResponse(id=r[0], username=r[1], role=r[2], created_at=r[3]) for r in rows]


@router.get("/{user_id}/profile", response_model=ProfileResponse)
async def get_user_profile(
    user_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ProfileResponse:
    profile_text = await request.app.state.profile_repo.get_profile(str(user_id), "unified")
    return ProfileResponse(profile_text=profile_text)


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user_role(
    user_id: int,
    body: RolePatchRequest,
    request: Request,
    current_user: User = Depends(require_role("manager")),
) -> UserResponse:
    if body.role not in ("user", "manager"):
        raise HTTPException(status_code=422, detail='role must be "user" or "manager"')
    user_repo = request.app.state.user_repo
    async with request.app.state.repo._conn.execute(
        "SELECT id, username, role, created_at FROM users WHERE id = ?", (user_id,)
    ) as cur:
        row = await cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="User not found")
    if row[0] == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot change your own role")
    await user_repo.update_role(user_id, body.role)
    return UserResponse(id=row[0], username=row[1], role=body.role, created_at=row[3])
