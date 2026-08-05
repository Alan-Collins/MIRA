"""Manager endpoints for runner images: /manager/runner-images.

A build is long-running, so it follows the spawn-and-poll shape the module
review already uses: ``POST .../build`` returns ``202`` immediately and the
client polls ``GET .../build-log?since=<offset>`` for new output. The log lives
on the row rather than in memory, so a page reload catches up mid-build and a
finished build's log is still readable afterwards.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field

from ..auth.middleware import require_role
from ..auth.models import User
from ..execution.image_build import (
    DOCKERFILE_MAX_BYTES,
    parse_packages_from_dockerfile,
    validate_dockerfile,
)
from ..storage.runner_image_repository import (
    RunnerImage,
    RunnerImageRepository,
    slugify_image_name,
)
from ..tasks import spawn

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/manager/runner-images")


def _repo(request: Request) -> RunnerImageRepository:
    return request.app.state.runner_image_repo


def _service(request: Request):
    return request.app.state.image_build_service


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class RunnerImageSummary(BaseModel):
    id: int
    slug: str
    title: str
    description: str
    packages: list[str]
    tag: str
    status: str
    default_mem_limit_mb: int | None
    is_builtin: bool
    built_at: str | None
    size_bytes: int | None


class RunnerImageDetail(RunnerImageSummary):
    dockerfile: str
    build_log: str
    image_digest: str | None


class RunnerImageListResponse(BaseModel):
    images: list[RunnerImageSummary]
    # Whether this deployment permits in-app builds at all (a Dockerfile build is
    # root-level execution on the host daemon). The UI hides build affordances
    # rather than offering a button that always 403s.
    builds_allowed: bool
    max_images: int


class CreateImageRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    dockerfile: str = Field(min_length=1)
    description: str = Field(default="", max_length=2000)
    packages: list[str] | None = None
    default_mem_limit_mb: int | None = Field(default=None, ge=64, le=8192)


class UpdateImageRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    dockerfile: str | None = None
    description: str | None = Field(default=None, max_length=2000)
    packages: list[str] | None = None
    default_mem_limit_mb: int | None = Field(default=None, ge=64, le=8192)


class ParsedDockerfileResponse(BaseModel):
    dockerfile: str
    packages: list[str]


class BuildLogResponse(BaseModel):
    status: str
    chunk: str
    offset: int
    # False once the build reaches a terminal state, so the client stops polling.
    building: bool


def _summary(image: RunnerImage) -> RunnerImageSummary:
    return RunnerImageSummary(
        id=image.id,
        slug=image.slug,
        title=image.title,
        description=image.description,
        packages=image.packages,
        tag=image.tag,
        status=image.status,
        default_mem_limit_mb=image.default_mem_limit_mb,
        is_builtin=image.is_builtin,
        built_at=image.built_at,
        size_bytes=image.size_bytes,
    )


def _detail(image: RunnerImage) -> RunnerImageDetail:
    return RunnerImageDetail(
        **_summary(image).model_dump(),
        dockerfile=image.dockerfile,
        build_log=image.build_log,
        image_digest=image.image_digest,
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("", response_model=RunnerImageListResponse)
async def list_images(
    request: Request, _user: User = Depends(require_role("manager"))
) -> RunnerImageListResponse:
    settings = request.app.state.settings
    return RunnerImageListResponse(
        images=[_summary(i) for i in await _repo(request).list()],
        builds_allowed=_service(request).builds_allowed,
        max_images=settings.max_runner_images,
    )


@router.get("/selectable", response_model=RunnerImageListResponse)
async def list_selectable_images(
    request: Request, _user: User = Depends(require_role("manager"))
) -> RunnerImageListResponse:
    """Only images that can actually run code — what every image picker offers.

    A draft or failed image must never appear as a choice: selecting one would
    silently fall back to the default at run time, which looks like the picker
    lying rather than like a build that has not happened yet.
    """
    settings = request.app.state.settings
    return RunnerImageListResponse(
        images=[_summary(i) for i in await _repo(request).list_ready()],
        builds_allowed=_service(request).builds_allowed,
        max_images=settings.max_runner_images,
    )


@router.post("/parse", response_model=ParsedDockerfileResponse)
async def parse_uploaded_dockerfile(
    request: Request,
    file: UploadFile = File(...),
    _user: User = Depends(require_role("manager")),
) -> ParsedDockerfileResponse:
    """Read an uploaded Dockerfile into text for the editor.

    Upload only *seeds* the editor — nothing is stored here. The row's
    ``dockerfile`` column is the source of truth and the uploaded file is never
    re-read, so the edit → build → read-log → fix loop stays entirely in-app.
    """
    raw = bytearray()
    while chunk := await file.read(64 * 1024):
        raw.extend(chunk)
        if len(raw) > DOCKERFILE_MAX_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Dockerfile exceeds the {DOCKERFILE_MAX_BYTES} byte limit.",
            )
    try:
        text = bytes(raw).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=422, detail="The file is not valid UTF-8 text."
        ) from exc
    return ParsedDockerfileResponse(
        dockerfile=text, packages=parse_packages_from_dockerfile(text)
    )


@router.post("", status_code=201, response_model=RunnerImageDetail)
async def create_image(
    body: CreateImageRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> RunnerImageDetail:
    repo = _repo(request)
    settings = request.app.state.settings

    existing = await repo.list()
    if len(existing) >= settings.max_runner_images + 1:  # +1 for the built-in row
        raise HTTPException(
            status_code=409,
            detail=(
                f"This deployment allows at most {settings.max_runner_images} custom "
                "images. Delete one before adding another."
            ),
        )

    try:
        slug = slugify_image_name(body.title)
        validate_dockerfile(body.dockerfile)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # The parsed packages are a convenience default only; an explicit list from
    # the manager always wins, because these tags are what the mentor persona is
    # told the image contains and so must be manager-confirmed.
    packages = (
        body.packages
        if body.packages is not None
        else parse_packages_from_dockerfile(body.dockerfile)
    )

    try:
        image = await repo.create(
            slug=slug,
            title=body.title,
            dockerfile=body.dockerfile,
            description=body.description,
            packages=packages,
            default_mem_limit_mb=body.default_mem_limit_mb,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _detail(image)


@router.get("/{image_id}", response_model=RunnerImageDetail)
async def get_image(
    image_id: int, request: Request, _user: User = Depends(require_role("manager"))
) -> RunnerImageDetail:
    image = await _repo(request).get(image_id)
    if image is None:
        raise HTTPException(status_code=404, detail="Image not found")
    return _detail(image)


@router.patch("/{image_id}", response_model=RunnerImageDetail)
async def update_image(
    image_id: int,
    body: UpdateImageRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> RunnerImageDetail:
    repo = _repo(request)
    if await repo.get(image_id) is None:
        raise HTTPException(status_code=404, detail="Image not found")
    if body.dockerfile is not None:
        try:
            validate_dockerfile(body.dockerfile)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        image = await repo.update(
            image_id,
            title=body.title,
            description=body.description,
            packages=body.packages,
            dockerfile=body.dockerfile,
            default_mem_limit_mb=body.default_mem_limit_mb,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _detail(image)


@router.delete("/{image_id}", status_code=204)
async def delete_image(
    image_id: int, request: Request, _user: User = Depends(require_role("manager"))
) -> Response:
    repo = _repo(request)
    image = await repo.get(image_id)
    if image is None:
        raise HTTPException(status_code=404, detail="Image not found")

    in_use = await _usage_counts(request, image_id)
    if any(in_use.values()):
        raise HTTPException(
            status_code=409,
            detail=(
                "This image is still selected by "
                + ", ".join(f"{n} {k}" for k, n in in_use.items() if n)
                + ". Point those at another image first."
            ),
        )

    try:
        await _service(request).delete(image_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(status_code=204)


async def _usage_counts(request: Request, image_id: int) -> dict[str, int]:
    """How many sections / modules / exercises still point at this image."""
    conn = request.app.state.repo._conn
    counts: dict[str, int] = {}
    for label, table in (
        ("sections", "course_sections"),
        ("modules", "course_modules"),
        ("exercises", "exercises"),
    ):
        async with conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE runner_image_id = ?", (image_id,)
        ) as cur:
            counts[label] = (await cur.fetchone())[0]
    return counts


@router.post("/{image_id}/build", status_code=202)
async def build_image(
    image_id: int, request: Request, _user: User = Depends(require_role("manager"))
) -> dict:
    """Kick off a build and return immediately; the client polls the log."""
    repo = _repo(request)
    service = _service(request)
    image = await repo.get(image_id)
    if image is None:
        raise HTTPException(status_code=404, detail="Image not found")
    if not service.builds_allowed:
        raise HTTPException(
            status_code=403,
            detail=(
                "In-app image builds are disabled on this deployment. Build the "
                "image outside MIRA and set MIRA_ALLOW_IMAGE_BUILDS to re-enable."
            ),
        )
    if image.is_builtin:
        raise HTTPException(
            status_code=422,
            detail="The built-in image is built outside MIRA and cannot be rebuilt here.",
        )
    if image.status == "building":
        raise HTTPException(status_code=409, detail="This image is already building.")

    async def _build() -> None:
        try:
            await service.build(image_id)
        except Exception as exc:  # refusals raced with another build
            logger.warning("image build for %s did not start: %s", image_id, exc)
            await repo.mark_failed(
                image_id, status="build_failed", message=f"Build could not start: {exc}"
            )

    # Mark building synchronously so an immediate poll (or a second click) sees
    # the state change rather than racing the spawned task.
    await repo.mark_building(image_id)
    spawn(_build())
    return {"status": "building"}


@router.get("/{image_id}/build-log", response_model=BuildLogResponse)
async def get_build_log(
    image_id: int,
    request: Request,
    since: int = Query(default=0, ge=0),
    _user: User = Depends(require_role("manager")),
) -> BuildLogResponse:
    image = await _repo(request).get(image_id)
    if image is None:
        raise HTTPException(status_code=404, detail="Image not found")
    log = image.build_log
    # `since` beyond the end means the log was reset or trimmed under the
    # client (a new build, or the size cap dropping the front). Resend it whole
    # rather than returning nothing and leaving the panel silently stale.
    start = since if since <= len(log) else 0
    return BuildLogResponse(
        status=image.status,
        chunk=log[start:],
        offset=len(log),
        building=image.status == "building",
    )
