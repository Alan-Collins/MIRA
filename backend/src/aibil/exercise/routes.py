"""Exercise HTTP endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..auth.middleware import require_auth, require_role
from ..auth.models import User
from ..storage.exercise_repository import Exercise

router = APIRouter(prefix="/exercises")


class ExerciseResponse(BaseModel):
    id: int
    kind: str
    title: str
    description: str | None
    manager_prompt: str | None
    topics: str | None
    is_active: bool
    created_at: str
    updated_at: str
    mode: str | None = None
    competence: str | None = None
    starter_code: str | None = None
    starter_code_language: str | None = None
    allow_student_reset: bool = True

    @classmethod
    def from_exercise(cls, ex: Exercise) -> "ExerciseResponse":
        return cls(
            id=ex.id,
            kind=ex.kind,
            title=ex.title,
            description=ex.description,
            manager_prompt=ex.manager_prompt,
            topics=ex.topics,
            is_active=ex.is_active,
            created_at=ex.created_at,
            updated_at=ex.updated_at,
            mode=ex.mode,
            competence=ex.competence,
            starter_code=ex.starter_code,
            starter_code_language=ex.starter_code_language,
            allow_student_reset=ex.allow_student_reset,
        )


class CreateExerciseRequest(BaseModel):
    kind: str
    title: str
    description: str | None = None
    manager_prompt: str | None = None
    topics: str | None = None
    mode: str | None = None
    competence: str | None = None
    starter_code: str | None = None
    starter_code_language: str | None = None
    allow_student_reset: bool = True


class UpdateExerciseRequest(BaseModel):
    title: str | None = None
    description: str | None = None
    manager_prompt: str | None = None
    topics: str | None = None
    mode: str | None = None
    competence: str | None = None
    starter_code: str | None = None
    starter_code_language: str | None = None
    allow_student_reset: bool | None = None


def _exercise_repo(request: Request):
    return request.app.state.exercise_repo


def _conv_repo(request: Request):
    return request.app.state.conv_repo


def _chat_service(request: Request):
    return request.app.state.chat_service


@router.post("", status_code=201, response_model=ExerciseResponse)
async def create_exercise(
    body: CreateExerciseRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ExerciseResponse:
    repo = _exercise_repo(request)
    ex = await repo.create(
        kind=body.kind,
        title=body.title,
        description=body.description,
        manager_prompt=body.manager_prompt,
        topics=body.topics,
        mode=body.mode,
        competence=body.competence,
        starter_code=body.starter_code,
        starter_code_language=body.starter_code_language,
        allow_student_reset=body.allow_student_reset,
    )
    return ExerciseResponse.from_exercise(ex)


@router.get("", response_model=list[ExerciseResponse])
async def list_exercises(
    kind: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[ExerciseResponse]:
    repo = _exercise_repo(request)
    exercises = await repo.list_by_kind(kind)
    return [ExerciseResponse.from_exercise(ex) for ex in exercises]


@router.get("/active", response_model=ExerciseResponse | None)
async def get_active_exercise(
    kind: str,
    request: Request,
    _user: User = Depends(require_auth),
) -> ExerciseResponse | None:
    repo = _exercise_repo(request)
    ex = await repo.get_active(kind)
    if ex is None:
        return None
    return ExerciseResponse.from_exercise(ex)


@router.put("/{exercise_id}", response_model=ExerciseResponse)
async def update_exercise(
    exercise_id: int,
    body: UpdateExerciseRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ExerciseResponse:
    repo = _exercise_repo(request)
    existing = await repo.get(exercise_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    fields = body.model_dump(exclude_unset=True)
    ex = await repo.update(exercise_id, **fields)
    conv_repo = _conv_repo(request)
    sessions = await conv_repo.get_active_sessions_for_exercise(exercise_id)
    for session in sessions:
        await conv_repo.archive_session(session.conv_id, "exercise_edit")
    chat_service = _chat_service(request)
    await chat_service.notify_exercise_reset(exercise_id)
    return ExerciseResponse.from_exercise(ex)


@router.delete("/{exercise_id}", status_code=204)
async def delete_exercise(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _exercise_repo(request)
    existing = await repo.get(exercise_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    await repo.delete(exercise_id)


@router.post("/{exercise_id}/activate", response_model=ExerciseResponse)
async def activate_exercise(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ExerciseResponse:
    repo = _exercise_repo(request)
    existing = await repo.get(exercise_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    await repo.set_active(exercise_id, existing.kind)
    ex = await repo.get(exercise_id)
    assert ex is not None
    return ExerciseResponse.from_exercise(ex)


@router.get("/{exercise_id}/session-count")
async def get_session_count(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    repo = _exercise_repo(request)
    existing = await repo.get(exercise_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    conv_repo = _conv_repo(request)
    sessions = await conv_repo.get_active_sessions_for_exercise(exercise_id)
    return {"active_count": len(sessions)}


@router.post("/{exercise_id}/deactivate", response_model=ExerciseResponse)
async def deactivate_exercise(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ExerciseResponse:
    repo = _exercise_repo(request)
    existing = await repo.get(exercise_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    ex = await repo.update(exercise_id, is_active=False)
    return ExerciseResponse.from_exercise(ex)
