"""Exercise HTTP endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.middleware import require_auth, require_role
from ..auth.models import User
from ..storage.exercise_repository import Exercise
from .service import screen_exercise_content
from .utils import assign_persona_names as _assign_persona_names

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
    focus: str | None = None
    starter_code: str | None = None
    starter_code_language: str | None = None
    allow_student_reset: bool = True
    persona_names: str | None = None
    created_by_user_id: str | None = None
    target_user_id: str | None = None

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
            focus=ex.focus,
            starter_code=ex.starter_code,
            starter_code_language=ex.starter_code_language,
            allow_student_reset=ex.allow_student_reset,
            persona_names=ex.persona_names,
            created_by_user_id=ex.created_by_user_id,
            target_user_id=ex.target_user_id,
        )


class CustomExerciseReportItem(BaseModel):
    exercise_id: int
    created_at: str
    kind: str
    mode: str | None
    user_id: str
    interacted: bool
    details: str | None
    title: str
    description: str | None
    manager_prompt: str | None
    topics: str | None
    focus: str | None
    starter_code: str | None


class ExerciseCountsResponse(BaseModel):
    counts: dict[str, int]


class CreateExerciseRequest(BaseModel):
    kind: str
    title: Annotated[str, Field(max_length=200)]
    description: Annotated[str | None, Field(max_length=2000)] = None
    manager_prompt: Annotated[str | None, Field(max_length=4000)] = None
    topics: Annotated[str | None, Field(max_length=8000)] = None
    mode: str | None = None
    focus: str | None = None
    starter_code: Annotated[str | None, Field(max_length=32000)] = None
    starter_code_language: str | None = None
    allow_student_reset: bool = True


class UpdateExerciseRequest(BaseModel):
    title: Annotated[str | None, Field(max_length=200)] = None
    description: Annotated[str | None, Field(max_length=2000)] = None
    manager_prompt: Annotated[str | None, Field(max_length=4000)] = None
    topics: Annotated[str | None, Field(max_length=8000)] = None
    mode: str | None = None
    focus: str | None = None
    starter_code: Annotated[str | None, Field(max_length=32000)] = None
    starter_code_language: str | None = None
    allow_student_reset: bool | None = None


def _exercise_repo(request: Request):
    return request.app.state.exercise_repo


def _conv_repo(request: Request):
    return request.app.state.conv_repo


def _chat_service(request: Request):
    return request.app.state.chat_service


def _llm_client(request: Request):
    return request.app.state.llm_client


def _prompt_loader(request: Request):
    return request.app.state.prompt_loader


@router.get("/active-list", response_model=list[ExerciseResponse])
async def list_active_exercises(
    kind: str,
    request: Request,
    user: User = Depends(require_auth),
) -> list[ExerciseResponse]:
    repo = _exercise_repo(request)
    exercises = await repo.list_active_by_kind(kind, user_id=user.username)
    return [ExerciseResponse.from_exercise(ex) for ex in exercises]


@router.get("/custom-report", response_model=list[CustomExerciseReportItem])
async def list_custom_exercises(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[CustomExerciseReportItem]:
    repo = _exercise_repo(request)
    records = await repo.list_all_custom_exercises()
    result = []
    for r in records:
        ex = r.exercise
        if ex.kind == "ta_office_hours":
            details = ex.topics
        else:
            details = ex.description
        result.append(CustomExerciseReportItem(
            exercise_id=ex.id,
            created_at=ex.created_at,
            kind=ex.kind,
            mode=ex.mode,
            user_id=ex.target_user_id or "",
            interacted=r.interacted,
            details=details,
            title=ex.title,
            description=ex.description,
            manager_prompt=ex.manager_prompt,
            topics=ex.topics,
            focus=ex.focus,
            starter_code=ex.starter_code,
        ))
    return result


@router.post("", status_code=201, response_model=ExerciseResponse)
async def create_exercise(
    body: CreateExerciseRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ExerciseResponse:
    is_safe, reason = await screen_exercise_content(
        _llm_client(request), _prompt_loader(request), body.manager_prompt
    )
    if not is_safe:
        raise HTTPException(
            status_code=422,
            detail=f"Exercise prompt was flagged as potentially unsafe: {reason}. Please rephrase.",
        )
    repo = _exercise_repo(request)
    ex = await repo.create(
        kind=body.kind,
        title=body.title,
        description=body.description,
        manager_prompt=body.manager_prompt,
        topics=body.topics,
        mode=body.mode,
        focus=body.focus,
        starter_code=body.starter_code,
        starter_code_language=body.starter_code_language,
        allow_student_reset=body.allow_student_reset,
        persona_names=_assign_persona_names(body.topics),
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


@router.get("/counts", response_model=ExerciseCountsResponse)
async def get_exercise_counts(
    request: Request,
    user: User = Depends(require_auth),
) -> ExerciseCountsResponse:
    conv_repo = _conv_repo(request)
    counts = await conv_repo.get_exercise_counts(user_id=user.username)
    return ExerciseCountsResponse(counts=counts)


@router.put("/{exercise_id}", response_model=ExerciseResponse)
async def update_exercise(
    exercise_id: int,
    body: UpdateExerciseRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ExerciseResponse:
    fields = body.model_dump(exclude_unset=True)
    if "manager_prompt" in fields:
        is_safe, reason = await screen_exercise_content(
            _llm_client(request), _prompt_loader(request), fields["manager_prompt"]
        )
        if not is_safe:
            raise HTTPException(
                status_code=422,
                detail=f"Exercise prompt was flagged as potentially unsafe: {reason}. Please rephrase.",
            )
    repo = _exercise_repo(request)
    existing = await repo.get(exercise_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    if "topics" in fields:
        fields["persona_names"] = _assign_persona_names(fields["topics"])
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
    await repo.activate(exercise_id)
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
