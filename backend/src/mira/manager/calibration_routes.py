"""Manager-only evidence-calibration endpoints (P4 measurement tooling).

The consumer is an instructor hand-labelling offline, so every endpoint trades
in files: a sample ZIP to label, a filled CSV to import, and a Markdown report.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from ..auth.middleware import require_role
from ..auth.models import User
from ..learning.calibration_service import CalibrationService

router = APIRouter(prefix="/manager/analytics/calibration")


def _service(request: Request) -> CalibrationService:
    return request.app.state.calibration_service


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


@router.get("/sample")
async def export_sample(
    request: Request,
    n: int = Query(20, ge=1, le=200),
    _user: User = Depends(require_role("manager")),
) -> Response:
    data = await _service(request).build_sample_zip(n=n)
    filename = f"mira_calibration_sample_{_today()}.zip"
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/labels")
async def import_labels(
    request: Request,
    labeller: str = Query("instructor", min_length=1),
    _user: User = Depends(require_role("manager")),
) -> dict:
    body = await request.body()
    csv_text = body.decode("utf-8-sig")
    return await _service(request).import_labels_csv(csv_text=csv_text, labeller=labeller)


@router.get("/report")
async def get_report(
    request: Request,
    labeller: str = Query("instructor", min_length=1),
    _user: User = Depends(require_role("manager")),
) -> Response:
    markdown = await _service(request).build_report_markdown(labeller=labeller)
    filename = f"mira_calibration_report_{labeller}_{_today()}.md"
    return Response(
        content=markdown,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
