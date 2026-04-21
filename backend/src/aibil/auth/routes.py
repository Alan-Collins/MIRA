"""Auth HTTP endpoints: POST /auth/login, GET /auth/me, POST /auth/change-password."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, field_validator

from .middleware import require_auth
from .models import User
from .password import hash_password, verify_password
from .tokens import create_access_token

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
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, request: Request) -> LoginResponse:
    user_repo = request.app.state.user_repo
    user = await user_repo.authenticate(body.username, body.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_access_token(user)
    return LoginResponse(token=token, role=user.role)


@router.get("/me", response_model=MeResponse)
async def me(current_user: User = Depends(require_auth)) -> MeResponse:
    return MeResponse(username=current_user.username, role=current_user.role)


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
    if not verify_password(body.current_password, hashed):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    new_hashed = hash_password(body.new_password)
    await user_repo.update_password(current_user.id, new_hashed)
    return {"message": "Password changed successfully"}
