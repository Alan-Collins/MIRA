"""Export endpoints: GET /export/me and GET /export/all."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from ..auth.middleware import require_auth, require_role
from ..auth.models import User
from .builder import build_all_users_zip, build_user_zip

router = APIRouter(prefix="/export")


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


@router.get("/me")
async def export_me(
    request: Request,
    current_user: User = Depends(require_auth),
) -> Response:
    conn = request.app.state.repo._conn
    data = await build_user_zip(conn, current_user.id, current_user.username)
    filename = f"mira_export_{current_user.username}_{_today()}.zip"
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/all")
async def export_all(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> Response:
    conn = request.app.state.repo._conn
    data = await build_all_users_zip(conn)
    filename = f"mira_export_all_{_today()}.zip"
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
