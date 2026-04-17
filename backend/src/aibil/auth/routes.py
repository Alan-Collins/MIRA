"""Auth HTTP endpoints: POST /auth/login, GET /auth/me."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from .middleware import require_auth
from .models import User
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
