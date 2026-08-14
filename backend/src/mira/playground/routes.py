"""Code-playground scratch files: manager-only upload/list/delete.

The playground has no exercise to inherit mounted files from, so a manager
stages them here instead. Same budget as an exercise's data files — the bytes
land in the same place in the container and cost the same to mount.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Path, Request, UploadFile
from pydantic import BaseModel

from ..auth.middleware import require_role
from ..auth.models import User
from ..exercise.file_service import resolved_data_files
from .file_service import InvalidFilename, PlaygroundFileStore, sanitize_filename

router = APIRouter(prefix="/manager/playground")


def _store(request: Request) -> PlaygroundFileStore:
    return request.app.state.playground_file_store


class PlaygroundFileResponse(BaseModel):
    filename: str
    size_bytes: int


class LoadFromExerciseResponse(BaseModel):
    # Returned so one call fills both halves of the playground sidebar: the
    # setup-script editor and the file list.
    before_script: str
    files: list[PlaygroundFileResponse]


@router.get("/files", response_model=list[PlaygroundFileResponse])
async def list_playground_files(
    request: Request,
    user: User = Depends(require_role("manager")),
) -> list[PlaygroundFileResponse]:
    return [
        PlaygroundFileResponse(filename=f.filename, size_bytes=f.size_bytes)
        for f in _store(request).list(user.id)
    ]


@router.post("/files", status_code=201, response_model=PlaygroundFileResponse)
async def upload_playground_file(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(require_role("manager")),
) -> PlaygroundFileResponse:
    try:
        filename = sanitize_filename(file.filename or "")
    except InvalidFilename as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    settings = request.app.state.settings
    store = _store(request)
    existing = next((f for f in store.list(user.id) if f.filename == filename), None)
    existing_size = existing.size_bytes if existing else 0
    current_total = store.total_bytes(user.id)

    data = bytearray()
    while chunk := await file.read(1024 * 1024):
        data.extend(chunk)
        if len(data) > settings.max_single_file_bytes:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"File exceeds the {settings.max_single_file_bytes} byte per-file limit."
                ),
            )
        if current_total - existing_size + len(data) > settings.max_exercise_files_bytes:
            raise HTTPException(
                status_code=413,
                detail=(
                    "Adding this file would exceed the playground's total data-file"
                    f" budget of {settings.max_exercise_files_bytes} bytes."
                ),
            )
    rec = store.add(user_id=user.id, filename=filename, data=bytes(data))
    return PlaygroundFileResponse(filename=rec.filename, size_bytes=rec.size_bytes)


@router.delete("/files/{filename}", status_code=204)
async def delete_playground_file(
    request: Request,
    filename: str = Path(...),
    user: User = Depends(require_role("manager")),
) -> None:
    if not _store(request).remove(user.id, filename):
        raise HTTPException(status_code=404, detail="File not found")


@router.post("/load-from-exercise/{exercise_id}", response_model=LoadFromExerciseResponse)
async def load_from_exercise(
    request: Request,
    exercise_id: int,
    user: User = Depends(require_role("manager")),
) -> LoadFromExerciseResponse:
    """Reproduce an exercise's sandbox here: its data files and its setup script.

    ``resolved_data_files`` rather than the file store directly, so a test draft
    contributes the source exercise's files too — the same set the real session
    would mount.
    """
    exercise = await request.app.state.exercise_repo.get(exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    pairs = await resolved_data_files(exercise, request.app.state.exercise_file_store)
    _store(request).copy_in(user_id=user.id, files=pairs)
    return LoadFromExerciseResponse(
        before_script=exercise.before_script or "",
        files=[
            PlaygroundFileResponse(filename=f.filename, size_bytes=f.size_bytes)
            for f in _store(request).list(user.id)
        ],
    )
