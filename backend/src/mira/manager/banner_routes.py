"""Student banner endpoints.

`GET /banner` is readable by any authenticated user so students can fetch the
current warning banner. `PUT /manager/banner` lets a manager set or clear it.
The banner's `updated_at` is bumped only when the text actually changes; it acts
as the dismissal version (students dismiss a version client-side, and a changed
banner re-shows for everyone).
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ..auth.middleware import require_auth, require_role
from ..auth.models import User

router = APIRouter()

_TEXT_KEY = "student_banner_text"
_UPDATED_AT_KEY = "student_banner_updated_at"


class BannerResponse(BaseModel):
    text: str
    updated_at: str


class BannerUpdateRequest(BaseModel):
    text: str


async def _read_banner(config_repo) -> BannerResponse:
    text = await config_repo.get(_TEXT_KEY)
    updated_at = await config_repo.get(_UPDATED_AT_KEY)
    return BannerResponse(text=text or "", updated_at=updated_at or "")


@router.get("/banner", response_model=BannerResponse)
async def get_banner(
    request: Request,
    _user: User = Depends(require_auth),
) -> BannerResponse:
    return await _read_banner(request.app.state.config_repo)


@router.put("/manager/banner", response_model=BannerResponse)
async def set_banner(
    body: BannerUpdateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> BannerResponse:
    config_repo = request.app.state.config_repo
    new_text = body.text.strip()
    current = await config_repo.get(_TEXT_KEY) or ""
    await config_repo.set(_TEXT_KEY, new_text)
    if new_text != current:
        await config_repo.set(_UPDATED_AT_KEY, datetime.now(timezone.utc).isoformat())
    return await _read_banner(config_repo)
