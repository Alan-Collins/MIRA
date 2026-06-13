"""User management endpoints: GET /users, POST /users, DELETE /users/{username}."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, field_validator

from .middleware import require_role
from .models import User

router = APIRouter(prefix="/users")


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
        if len(v) < 3:
            raise ValueError("username must be at least 3 characters")
        if not re.fullmatch(r"[a-zA-Z0-9_]+", v):
            raise ValueError("username must contain only alphanumeric characters and underscores")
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
