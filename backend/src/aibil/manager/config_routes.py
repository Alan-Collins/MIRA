"""Manager config endpoints: GET /manager/config, PATCH /manager/config."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ..auth.middleware import require_role
from ..auth.models import User

router = APIRouter(prefix="/manager/config")


class ConfigResponse(BaseModel):
    config: dict[str, str]


class ConfigPatchRequest(BaseModel):
    updates: dict[str, str]


@router.get("", response_model=ConfigResponse)
async def get_config(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ConfigResponse:
    config_repo = request.app.state.config_repo
    return ConfigResponse(config=await config_repo.list_all())


@router.patch("", response_model=ConfigResponse)
async def patch_config(
    body: ConfigPatchRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ConfigResponse:
    config_repo = request.app.state.config_repo
    for key, value in body.updates.items():
        await config_repo.set(key, value)
    return ConfigResponse(config=await config_repo.list_all())
