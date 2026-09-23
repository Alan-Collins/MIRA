"""Course timeline HTTP endpoints."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import base64
from typing import Annotated, Any, Literal
from uuid import uuid4

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from ..auth.middleware import require_auth, require_role
from ..auth.models import User
from ..course.coverage import untargeted_criteria
from ..course.criterion_lint import lint_criteria, lint_objective
from ..course.criterion_pruning import prune_exercise_targeting
from ..course.verbs import DEFAULT_VERB, normalize_verb
from ..course.assignment_digest_service import (
    AssignmentDigestAlreadyRunning,
    AssignmentDigestService,
    digest_is_stale,
)
from ..course.material_indexing_service import (
    MaterialIndexingAlreadyRunning,
    MaterialIndexingService,
)
from ..course.module_review_export import render_review_markdown
from ..course.module_review_fixes import (
    FIX_HANDLERS,
    FixContext,
    FixPreconditionError,
)
from ..course.module_review_service import (
    ModuleReviewAlreadyRunning,
    ModuleReviewService,
)
from ..course.runner_image_defaults import resolve_image_for
from ..course.objective_extraction_service import (
    ObjectiveExtractionAlreadyRunning,
    ObjectiveExtractionService,
)
from ..course.package_export import CoursePackageExporter
from ..course.package_import import CoursePackageImporter, ImportOptions
from ..course.visibility import (
    assignment_solution_visible,
    is_window_visible,
    normalize_schedule_timestamp,
)
from ..learning.mentor_tools import (
    get_assignment_context as build_assignment_context,
    get_current_course_context as build_current_course_context,
)
from ..learning.state_service import LearningStateService
from ..storage.course_repository import (
    CourseAssignment,
    CourseRepository,
    ObjectiveCoverage,
    ObjectiveExtractionCandidate,
)
from ..storage.exercise_repository import ExerciseRepository
from ..storage.module_review_repository import ModuleReviewRepository
from ..storage.pipeline_audit_repository import PipelineAuditRepository

router = APIRouter(prefix="/courses")
template_router = APIRouter(prefix="/course-templates")
MaterialContentType = Literal["markdown", "text"]


def _uid(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_at(at: str | None) -> datetime:
    if not at:
        return _now()
    try:
        return datetime.fromisoformat(at.replace(" ", "+"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid datetime for 'at'") from exc


def _repo(request: Request) -> CourseRepository:
    return request.app.state.course_repo


def _exercise_repo(request: Request) -> ExerciseRepository:
    return request.app.state.exercise_repo


def _audit_repo(request: Request) -> PipelineAuditRepository:
    return request.app.state.pipeline_audit_repo


def _objective_extraction_service(request: Request) -> ObjectiveExtractionService:
    return request.app.state.objective_extraction_service


def _material_indexing_service(request: Request) -> MaterialIndexingService:
    return request.app.state.material_indexing_service


def _assignment_digest_service(request: Request) -> AssignmentDigestService:
    return request.app.state.assignment_digest_service


def _learning_state_service(request: Request) -> LearningStateService:
    return request.app.state.learning_state_service


def _module_review_service(request: Request) -> ModuleReviewService:
    return request.app.state.module_review_service


def _module_review_repo(request: Request) -> ModuleReviewRepository:
    return request.app.state.module_review_repo


async def _run_or_404(repo: CourseRepository, run_slug: str):
    run = await repo.get_run_by_slug(run_slug)
    if run is None:
        raise HTTPException(status_code=404, detail="Course run not found")
    return run


async def _check_module(repo: CourseRepository, course_run_id: int, module_id: int | None) -> None:
    if module_id is None:
        return
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != course_run_id:
        raise HTTPException(status_code=404, detail="Module not found for course run")


async def _check_section(repo: CourseRepository, course_run_id: int, section_id: int | None) -> None:
    if section_id is None:
        return
    section = await repo.get_section(section_id)
    if section is None or section.course_run_id != course_run_id:
        raise HTTPException(status_code=404, detail="Section not found for course run")


async def _check_runner_image(request: Request, image_id: int | None) -> None:
    """Reject a selection that names an image this deployment does not have.

    A dangling FK would silently fall back to the default image at run time,
    which reads as the picker having lied rather than as a misconfiguration.
    """
    if image_id is None:
        return
    repo = getattr(request.app.state, "runner_image_repo", None)
    if repo is None:
        return
    if await repo.get(image_id) is None:
        raise HTTPException(status_code=422, detail="Runner image not found")


def _dump(record: Any) -> dict[str, Any]:
    return asdict(record)


def _dump_candidate(candidate: Any) -> dict[str, Any]:
    """Dump an objective candidate annotated with advisory per-criterion lint warnings.

    ``criterion_warnings`` is parallel to ``criteria`` (one list of warnings per
    criterion). Purely advisory — it never blocks approval; the candidate-review UI
    surfaces it to nudge managers toward gradeable criteria.
    """
    data = _dump(candidate)
    data["criterion_warnings"] = lint_criteria(candidate.criteria, candidate.label)
    data["objective_warnings"] = lint_objective(candidate.label, candidate.criteria)
    return data


async def _candidate_or_404(
    repo: CourseRepository,
    course_run_id: int,
    candidate_id: int,
) -> ObjectiveExtractionCandidate:
    candidate = await repo.get_objective_candidate(candidate_id)
    if candidate is None or candidate.course_run_id != course_run_id:
        raise HTTPException(status_code=404, detail="Objective candidate not found")
    return candidate


def _solution_locked_reason(assignment: CourseAssignment, at: datetime) -> str | None:
    if assignment_solution_visible(assignment.solution_visible_from, at):
        return None
    if assignment.solution_visible_from:
        return "before_solution_visible_from"
    return "no_solution_visible_from"


class CourseTemplateRequest(BaseModel):
    slug: Annotated[str, Field(max_length=120)]
    title: Annotated[str, Field(max_length=200)]
    description: Annotated[str | None, Field(max_length=2000)] = None


class CourseTemplateUpdateRequest(BaseModel):
    slug: Annotated[str | None, Field(max_length=120)] = None
    title: Annotated[str | None, Field(max_length=200)] = None
    description: Annotated[str | None, Field(max_length=2000)] = None


class CourseRunRequest(BaseModel):
    slug: Annotated[str, Field(max_length=120)]
    title: Annotated[str, Field(max_length=200)]
    template_id: int | None = None
    starts_at: str | None = None
    ends_at: str | None = None
    timezone: str = "America/New_York"


class CourseRunUpdateRequest(BaseModel):
    slug: Annotated[str | None, Field(max_length=120)] = None
    title: Annotated[str | None, Field(max_length=200)] = None
    template_id: int | None = None
    starts_at: str | None = None
    ends_at: str | None = None
    timezone: str | None = None


# The only code languages the sandbox runner and CodeField editor support.
CodeLanguage = Literal["python", "bash"]


class SectionRequest(BaseModel):
    slug: Annotated[str, Field(max_length=120)]
    title: Annotated[str, Field(max_length=200)]
    position: int = 0
    language: CodeLanguage = "python"
    # Default sandbox image for exercises authored under this section. None =
    # the deployment default. Copied down at save like `language`, never
    # resolved at run time.
    runner_image_id: int | None = None


class SectionUpdateRequest(BaseModel):
    slug: Annotated[str | None, Field(max_length=120)] = None
    title: Annotated[str | None, Field(max_length=200)] = None
    position: int | None = None
    language: CodeLanguage | None = None
    runner_image_id: int | None = None


class SectionReorderRequest(BaseModel):
    section_ids: list[int]


class ModuleRequest(BaseModel):
    section_id: int
    slug: Annotated[str, Field(max_length=120)]
    title: Annotated[str, Field(max_length=200)]
    position: int = 0
    starts_at: str | None = None
    ends_at: str | None = None
    # None = inherit the section's language.
    language: CodeLanguage | None = None
    # None = inherit the section's image.
    runner_image_id: int | None = None


class ModuleUpdateRequest(BaseModel):
    section_id: int | None = None
    slug: Annotated[str | None, Field(max_length=120)] = None
    title: Annotated[str | None, Field(max_length=200)] = None
    position: int | None = None
    starts_at: str | None = None
    ends_at: str | None = None
    language: CodeLanguage | None = None
    runner_image_id: int | None = None


class MaterialRequest(BaseModel):
    module_id: int | None = None
    slug: Annotated[str, Field(max_length=120)]
    title: Annotated[str, Field(max_length=200)]
    content_type: MaterialContentType = "markdown"
    body: str
    status: str = "available"
    available_from: str | None = None
    available_until: str | None = None
    archived_at: str | None = None


class MaterialUpdateRequest(BaseModel):
    module_id: int | None = None
    slug: Annotated[str | None, Field(max_length=120)] = None
    title: Annotated[str | None, Field(max_length=200)] = None
    content_type: MaterialContentType | None = None
    body: str | None = None
    status: str | None = None
    available_from: str | None = None
    available_until: str | None = None
    archived_at: str | None = None


def _blank_if_null(value: str | None) -> str:
    """The course form sends a cleared field as null; a help policy's "unset" is ''."""
    return "" if value is None else value


def _clean_synopsis(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        raise ValueError("synopsis must not be blank")
    return value


def _clean_aliases(values: list[str] | None) -> list[str] | None:
    if values is None:
        return None
    out: list[str] = []
    for raw in values:
        name = raw.strip()
        if name and name not in out:
            out.append(name)
    return out


class AssignmentRequest(BaseModel):
    module_id: int | None = None
    slug: Annotated[str, Field(max_length=120)]
    title: Annotated[str, Field(max_length=200)]
    prompt_body: str
    solution_body: str | None = None
    status: str = "available"
    release_at: str | None = None
    due_at: str | None = None
    solution_visible_from: str | None = None
    pre_due_help_policy: str = ""
    post_due_help_policy: str = ""
    archived_at: str | None = None
    # Required: the mentor tells assignments apart by it ("do you mean the one
    # where you write homolog_identify.sh?").
    synopsis: Annotated[str, Field(max_length=200)]
    aliases: Annotated[list[Annotated[str, Field(max_length=80)]], Field(max_length=10)] = []

    @field_validator("pre_due_help_policy", "post_due_help_policy", mode="before")
    @classmethod
    def _policy(cls, value: str | None) -> str:
        return _blank_if_null(value)

    @field_validator("synopsis")
    @classmethod
    def _synopsis(cls, value: str | None) -> str | None:
        return _clean_synopsis(value)

    @field_validator("aliases")
    @classmethod
    def _aliases(cls, value: list[str] | None) -> list[str] | None:
        return _clean_aliases(value)


class AssignmentUpdateRequest(BaseModel):
    module_id: int | None = None
    slug: Annotated[str | None, Field(max_length=120)] = None
    title: Annotated[str | None, Field(max_length=200)] = None
    prompt_body: str | None = None
    solution_body: str | None = None
    status: str | None = None
    release_at: str | None = None
    due_at: str | None = None
    solution_visible_from: str | None = None
    pre_due_help_policy: str | None = None
    post_due_help_policy: str | None = None
    archived_at: str | None = None
    synopsis: Annotated[str | None, Field(max_length=200)] = None
    aliases: Annotated[list[Annotated[str, Field(max_length=80)]] | None, Field(max_length=10)] = None

    # Validators run only on fields the client actually sent, so a None here is
    # an explicit null. Clearing a policy means "use the default"; clearing a
    # required field is an error, not a NOT NULL crash in SQLite.
    @field_validator("pre_due_help_policy", "post_due_help_policy", mode="before")
    @classmethod
    def _policy(cls, value: str | None) -> str:
        return _blank_if_null(value)

    @field_validator("slug", "title", "prompt_body", "status", "synopsis", mode="before")
    @classmethod
    def _required(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("must not be empty")
        return value

    @field_validator("synopsis")
    @classmethod
    def _synopsis(cls, value: str | None) -> str | None:
        return _clean_synopsis(value)

    @field_validator("aliases")
    @classmethod
    def _aliases(cls, value: list[str] | None) -> list[str] | None:
        return _clean_aliases(value)


class CriterionPayload(BaseModel):
    # Identity of an *existing* criterion the manager is editing in place. Absent (or
    # unknown) means "create a new one". Carrying it is what lets a reworded criterion
    # keep its uid — and therefore keep every exercise, evidence row and mastery state
    # that references it. See `_reconcile_criteria`.
    criterion_uid: Annotated[str | None, Field(max_length=64)] = None
    label: Annotated[str, Field(min_length=1, max_length=400)]
    verb: str = DEFAULT_VERB

    @field_validator("verb", mode="before")
    @classmethod
    def _normalize_verb(cls, value: Any) -> str:
        # Coerce any unrecognised / missing verb to the canonical fallback rather than
        # rejecting the whole payload.
        return normalize_verb(value if isinstance(value, str) else None)


class ObjectiveRequest(BaseModel):
    module_id: int
    slug: Annotated[str, Field(max_length=120)]
    label: Annotated[str, Field(max_length=200)]
    description: str | None = None
    source: str = "manual"
    status: str = "approved"
    criteria: list[CriterionPayload] | None = None


class ObjectiveUpdateRequest(BaseModel):
    module_id: int | None = None
    slug: Annotated[str | None, Field(max_length=120)] = None
    label: Annotated[str | None, Field(max_length=200)] = None
    description: str | None = None
    source: str | None = None
    status: str | None = None
    practice_excluded: bool | None = None
    criteria: list[CriterionPayload] | None = None


class ObjectiveCandidateUpdateRequest(BaseModel):
    slug: Annotated[str | None, Field(min_length=1, max_length=120)] = None
    label: Annotated[str | None, Field(min_length=1, max_length=200)] = None
    description: str | None = None
    rationale: str | None = None
    source_material_slugs: list[Annotated[str, Field(min_length=1, max_length=120)]] | None = None
    criteria: list[CriterionPayload] | None = None


class CoursePackageImportRequest(BaseModel):
    package_base64: str
    mode: str = "fresh_run"
    target_slug: Annotated[str | None, Field(max_length=120)] = None
    target_title: Annotated[str | None, Field(max_length=200)] = None
    selected_modules: list[str] | None = None
    date_shift_days: int = 0


def _import_options(body: CoursePackageImportRequest) -> ImportOptions:
    return ImportOptions(
        mode=body.mode,
        target_slug=body.target_slug,
        target_title=body.target_title,
        selected_modules=body.selected_modules,
        date_shift_days=body.date_shift_days,
    )


def _package_bytes(body: CoursePackageImportRequest) -> bytes:
    try:
        return base64.b64decode(body.package_base64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="package_base64 must be valid base64") from exc


@template_router.get("")
async def list_templates(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    return [_dump(item) for item in await _repo(request).list_templates()]


@template_router.post("", status_code=201)
async def create_template(
    body: CourseTemplateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    template = await _repo(request).create_template(
        template_uid=_uid("template"),
        slug=body.slug,
        title=body.title,
        description=body.description,
    )
    return _dump(template)


@template_router.get("/{template_slug}")
async def get_template(
    template_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    template = await _repo(request).get_template_by_slug(template_slug)
    if template is None:
        raise HTTPException(status_code=404, detail="Course template not found")
    return _dump(template)


@template_router.put("/{template_slug}")
async def update_template(
    template_slug: str,
    body: CourseTemplateUpdateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    template = await repo.get_template_by_slug(template_slug)
    if template is None:
        raise HTTPException(status_code=404, detail="Course template not found")
    return _dump(await repo.update_template(template.id, **body.model_dump(exclude_unset=True)))


@router.get("")
async def list_courses(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    return [_dump(item) for item in await _repo(request).list_runs()]


@router.post("", status_code=201)
async def create_course(
    body: CourseRunRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    if body.template_id is not None and await repo.get_template(body.template_id) is None:
        raise HTTPException(status_code=404, detail="Course template not found")
    run = await repo.create_run(
        run_uid=_uid("run"),
        template_id=body.template_id,
        slug=body.slug,
        title=body.title,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        timezone=body.timezone,
    )
    return _dump(run)


@router.get("/{run_slug}/package")
async def export_course_package(
    run_slug: str,
    request: Request,
    include_mentor_exercises: bool = False,
    _user: User = Depends(require_role("manager")),
) -> Response:
    """The course as a portable package.

    ``include_mentor_exercises`` carries the exercises the mentor built for
    individual students along with it, as course exercises that arrive as drafts.
    Opt-in: a package is the course, and those belong to one student each.
    """
    exporter = CoursePackageExporter(
        course_repo=_repo(request),
        exercise_repo=_exercise_repo(request),
        file_store=request.app.state.exercise_file_store,
        image_repo=getattr(request.app.state, "runner_image_repo", None),
    )
    try:
        payload = await exporter.build_package(
            run_slug, include_mentor_exercises=include_mentor_exercises
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=payload,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{run_slug}-course-package.zip"'},
    )


@router.post("/packages/preview")
async def preview_course_package_import(
    body: CoursePackageImportRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    importer = CoursePackageImporter(
        course_repo=_repo(request),
        exercise_repo=_exercise_repo(request),
        file_store=request.app.state.exercise_file_store,
        image_repo=getattr(request.app.state, "runner_image_repo", None),
    )
    return await importer.preview(_package_bytes(body), _import_options(body))


@router.post("/packages/import")
async def execute_course_package_import(
    body: CoursePackageImportRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    importer = CoursePackageImporter(
        course_repo=_repo(request),
        exercise_repo=_exercise_repo(request),
        file_store=request.app.state.exercise_file_store,
        image_repo=getattr(request.app.state, "runner_image_repo", None),
    )
    result = await importer.execute(_package_bytes(body), _import_options(body))
    if result.get("errors"):
        raise HTTPException(status_code=422, detail=result["errors"])
    if result.get("conflicts"):
        raise HTTPException(status_code=409, detail=result["conflicts"])
    return result


@router.get("/{run_slug}")
async def get_course(
    run_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    coverage = await repo.objective_coverage(run.id, exercise_repo=_exercise_repo(request))
    assignments = await repo.list_assignments(run.id)
    assignment_digests = {
        a.slug: [_digest_dump(d, a) for d in await repo.list_assignment_digests(a.id)]
        for a in assignments
    }
    return {
        "run": _dump(run),
        "sections": [_dump(item) for item in await repo.list_sections(run.id)],
        "modules": [_dump(item) for item in await repo.list_modules(run.id)],
        "materials": [_dump(item) for item in await repo.list_materials(run.id)],
        "assignments": [_dump(item) for item in assignments],
        "assignment_digests": assignment_digests,
        "objectives": [_dump(item) for item in await repo.list_objectives(run.id)],
        "objective_candidates": [
            _dump_candidate(item)
            for item in await repo.list_objective_candidates(course_run_id=run.id)
        ],
        "coverage": _coverage_payload(
            await _coverage_entries_with_criteria(repo, coverage), run
        ),
    }


@router.put("/{run_slug}")
async def update_course(
    run_slug: str,
    body: CourseRunUpdateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    return _dump(await repo.update_run(run.id, **body.model_dump(exclude_unset=True)))


@router.delete("/{run_slug}", status_code=204)
async def delete_course_run(
    run_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    # Collect these *before* the delete — afterwards there is no row left to name
    # the directories, and the bytes on disk become unreferenced permanently.
    exercise_ids = await repo.exercise_ids_for_run(run.id)
    await repo.delete_run(run.id)
    # Only once the delete has committed: file removal is not transactional, so
    # doing it first would destroy a student's data files for a delete that then
    # rolled back.
    file_store = getattr(request.app.state, "exercise_file_store", None)
    if file_store is not None:
        for exercise_id in exercise_ids:
            file_store.remove_exercise_dir(exercise_id)


@router.get("/{run_slug}/delete-impact")
async def course_run_delete_impact(
    run_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, int]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    return await repo.count_run_children(run.id)


def _untargeted_criteria(
    c: ObjectiveCoverage, criteria: list[Any]
) -> list[dict[str, Any]]:
    """Criteria of a covered objective targeted by none of its active exercises.

    Thin adapter over the shared ``coverage.untargeted_criteria`` (also used by the
    module-review ``orphan_criterion`` check) — a permanent mastery blocker (the "orphan
    criterion" trap), surfaced as a publish-time warning, not a block.
    """
    return untargeted_criteria(c.objective.slug, criteria, c.targeting_exercises)


# Coverage statuses that stop a run from being published. "needs_attention" is an
# approved objective no exercise targets; "partly_covered" is one whose exercises leave
# a criterion untargeted, which no student can ever master (see `_untargeted_criteria`).
BLOCKING_COVERAGE_STATUSES = ("needs_attention", "partly_covered")

# Machine-readable cause per blocking status, returned in the publish 409 so the UI can
# explain *why* an objective blocks without re-deriving it.
_BLOCK_REASONS = {"needs_attention": "no_exercises", "partly_covered": "untargeted_criteria"}


def _coverage_entry(
    c: ObjectiveCoverage, criteria: list[Any] | None = None
) -> dict[str, Any]:
    untargeted = _untargeted_criteria(c, criteria) if criteria is not None else []
    if c.objective.practice_excluded:
        # Exclusion outranks the criterion check: the manager has said no exercise is
        # needed here, so an untargeted criterion is the expected state, not a blocker.
        status = "excluded"
    elif not c.covered:
        status = "needs_attention"
    elif untargeted:
        status = "partly_covered"
    else:
        status = "covered"
    entry: dict[str, Any] = {
        "objective": _dump(c.objective),
        "covered": c.covered,
        "practice_excluded": c.objective.practice_excluded,
        "status": status,
        "targeting_exercises": [
            {"id": e.id, "title": e.title, "kind": e.kind} for e in c.targeting_exercises
        ],
    }
    # The exercise-authoring criterion-selector tree needs each objective's
    # mastery criteria inline (D4a). Included only where the caller supplied them.
    if criteria is not None:
        entry["criteria"] = [_dump(crit) for crit in criteria]
        entry["untargeted_criteria"] = untargeted
    return entry


async def _coverage_entries_with_criteria(
    repo: CourseRepository, coverage: list[ObjectiveCoverage]
) -> list[dict[str, Any]]:
    """Coverage entries annotated with each objective's mastery criteria."""
    return [
        _coverage_entry(c, await repo.list_criteria_for_objective(c.objective.id))
        for c in coverage
    ]


def _coverage_payload(entries: list[dict[str, Any]], run: Any) -> dict[str, Any]:
    """The coverage/publish-readiness payload shared by GET course and GET coverage.

    ``criteria_gap_count`` is the number of ``partly_covered`` objectives — those with a
    criterion no active exercise targets — so the UI can badge the surface without walking
    every entry. Excluded objectives are not counted: no exercise is expected to target them.
    """
    return {
        "objectives": entries,
        "ready": not any(e["status"] in BLOCKING_COVERAGE_STATUSES for e in entries),
        "criteria_gap_count": sum(1 for e in entries if e["status"] == "partly_covered"),
        "published": run.published,
        "published_at": run.published_at,
    }


@router.get("/{run_slug}/coverage")
async def course_coverage(
    run_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    coverage = await repo.objective_coverage(run.id, exercise_repo=_exercise_repo(request))
    return _coverage_payload(await _coverage_entries_with_criteria(repo, coverage), run)


@router.post("/{run_slug}/publish")
async def publish_course(
    run_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    """Mark a run published. Blocked until every approved objective is excluded, or
    targeted by an exercise on *every* one of its mastery criteria — a criterion no
    exercise targets can never be mastered, so it blocks just like a missing exercise."""
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    coverage = await repo.objective_coverage(run.id, exercise_repo=_exercise_repo(request))
    entries = await _coverage_entries_with_criteria(repo, coverage)
    unresolved = [e for e in entries if e["status"] in BLOCKING_COVERAGE_STATUSES]
    if unresolved:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "objectives_uncovered",
                "objectives": [
                    {
                        "id": e["objective"]["id"],
                        "slug": e["objective"]["slug"],
                        "label": e["objective"]["label"],
                        "module_id": e["objective"]["module_id"],
                        "reason": _BLOCK_REASONS[e["status"]],
                    }
                    for e in unresolved
                ],
            },
        )
    updated = await repo.update_run(
        run.id, published=True, published_at=_now().isoformat()
    )
    return _dump(updated)


@router.post("/{run_slug}/sections", status_code=201)
async def create_section(
    run_slug: str,
    body: SectionRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    await _check_runner_image(request, body.runner_image_id)
    try:
        section = await repo.create_section(
            section_uid=_uid("section"),
            course_run_id=run.id,
            slug=body.slug,
            title=body.title,
            position=body.position,
            language=body.language,
            runner_image_id=body.runner_image_id,
        )
    except aiosqlite.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Section slug already exists. Rename to a unique slug.",
        ) from exc
    return _dump(section)


@router.get("/{run_slug}/sections")
async def list_sections(
    run_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    return [_dump(item) for item in await repo.list_sections(run.id)]


@router.put("/{run_slug}/sections/reorder")
async def reorder_sections(
    run_slug: str,
    body: SectionReorderRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    try:
        sections = await repo.reorder_sections(run.id, body.section_ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [_dump(item) for item in sections]


@router.put("/{run_slug}/sections/{section_id}")
async def update_section(
    run_slug: str,
    section_id: int,
    body: SectionUpdateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    section = await repo.get_section(section_id)
    if section is None or section.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Section not found")
    if "runner_image_id" in body.model_fields_set:
        await _check_runner_image(request, body.runner_image_id)
    try:
        updated = await repo.update_section(section_id, **body.model_dump(exclude_unset=True))
    except aiosqlite.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Section slug already exists. Rename to a unique slug.",
        ) from exc
    return _dump(updated)


@router.delete("/{run_slug}/sections/{section_id}", status_code=204)
async def delete_section(
    run_slug: str,
    section_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    section = await repo.get_section(section_id)
    if section is None or section.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Section not found")
    await repo.delete_section(section_id)


@router.get("/{run_slug}/sections/{section_id}/delete-impact")
async def section_delete_impact(
    run_slug: str,
    section_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, int]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    section = await repo.get_section(section_id)
    if section is None or section.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Section not found")
    return await repo.count_section_children(section_id)


@router.post("/{run_slug}/modules", status_code=201)
async def create_module(
    run_slug: str,
    body: ModuleRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    await _check_section(repo, run.id, body.section_id)
    await _check_runner_image(request, body.runner_image_id)
    module = await repo.create_module(
        module_uid=_uid("module"),
        course_run_id=run.id,
        section_id=body.section_id,
        slug=body.slug,
        title=body.title,
        position=body.position,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        language=body.language,
        runner_image_id=body.runner_image_id,
    )
    return _dump(module)


@router.get("/{run_slug}/modules")
async def list_modules(
    run_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    return [_dump(item) for item in await repo.list_modules(run.id)]


@router.get("/{run_slug}/modules/{module_id}")
async def get_module(
    run_slug: str,
    module_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module not found")
    return _dump(module)


@router.put("/{run_slug}/modules/{module_id}")
async def update_module(
    run_slug: str,
    module_id: int,
    body: ModuleUpdateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module not found")
    if body.section_id is not None:
        await _check_section(repo, run.id, body.section_id)
    if "runner_image_id" in body.model_fields_set:
        await _check_runner_image(request, body.runner_image_id)
    try:
        updated = await repo.update_module(module_id, **body.model_dump(exclude_unset=True))
    except aiosqlite.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Module slug already exists. Rename to a unique slug.",
        ) from exc
    return _dump(updated)


@router.get("/{run_slug}/modules/{module_id}/default-image")
async def get_module_default_image(
    run_slug: str,
    module_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    """The image a new exercise under this module should inherit.

    The exercise form pre-fills from this and shows ``source`` as provenance
    ("from section 'Data Analysis'"), so a manager can see whether they are
    accepting an inherited default or overriding one. Resolution happens here,
    at authoring time — nothing walks the chain on a student's turn.
    """
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module not found")
    resolved = await resolve_image_for(repo, module_id=module_id)
    return {"runner_image_id": resolved.image_id, "source": resolved.source}


@router.get("/{run_slug}/modules/{module_id}/apply-image")
async def preview_module_image_sweep(
    run_slug: str,
    module_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    """How many of this module's exercises the sweep would re-image."""
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module not found")
    resolved = await resolve_image_for(repo, module_id=module_id)
    stale = await _exercises_needing_image(request, module_id, resolved.image_id)
    return {
        "runner_image_id": resolved.image_id,
        "source": resolved.source,
        "would_change": len(stale),
        "titles": [ex.title for ex in stale[:20]],
    }


@router.post("/{run_slug}/modules/{module_id}/apply-image")
async def apply_module_image_sweep(
    run_slug: str,
    module_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    """Copy this module's image onto every exercise under it.

    Because images are copied down at save rather than resolved at run time,
    changing a module's image does not move the exercises already authored
    beneath it — deliberately, so an exercise validated against an image keeps
    it. This is the explicit opt-in that moves them, after the manager has seen
    the preview count.
    """
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module not found")
    resolved = await resolve_image_for(repo, module_id=module_id)
    stale = await _exercises_needing_image(request, module_id, resolved.image_id)
    exercise_repo = request.app.state.exercise_repo
    for exercise in stale:
        await exercise_repo.update(exercise.id, runner_image_id=resolved.image_id)
    return {"runner_image_id": resolved.image_id, "changed": len(stale)}


async def _exercises_needing_image(request: Request, module_id: int, image_id: int | None):
    """This module's exercises whose stored image differs from the resolved one."""
    exercise_repo = request.app.state.exercise_repo
    return [
        ex
        for ex in await exercise_repo.list_by_module(module_id)
        if ex.runner_image_id != image_id
    ]


@router.delete("/{run_slug}/modules/{module_id}", status_code=204)
async def delete_module(
    run_slug: str,
    module_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module not found")
    await repo.delete_module(module_id)


@router.get("/{run_slug}/modules/{module_id}/delete-impact")
async def module_delete_impact(
    run_slug: str,
    module_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, int]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module not found")
    return await repo.count_module_children(module_id)


@router.post("/{run_slug}/modules/{module_id}/objective-extraction", status_code=201)
async def trigger_objective_extraction(
    run_slug: str,
    module_id: int,
    request: Request,
    user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module not found")
    try:
        candidates = await _objective_extraction_service(request).extract_for_module(
            course_run_slug=run.slug,
            module_slug=module.slug,
            triggered_by_user_id=user.id,
        )
    except ObjectiveExtractionAlreadyRunning as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [_dump(candidate) for candidate in candidates]


class ObjectiveSeedInput(BaseModel):
    label: Annotated[str, Field(min_length=1, max_length=1000)]
    description: Annotated[str | None, Field(max_length=2000)] = None
    criteria: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(
        default_factory=list
    )


class ObjectiveSeedsRequest(BaseModel):
    objectives: list[ObjectiveSeedInput] = Field(default_factory=list)
    criteria: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(
        default_factory=list
    )


def _seeds_request_to_rows(body: ObjectiveSeedsRequest) -> list[dict[str, Any]]:
    """Flatten the nested UI seed shape into repository rows with unique uids + order."""
    rows: list[dict[str, Any]] = []
    position = 0
    for objective in body.objectives:
        obj_uid = _uid("seed")
        rows.append(
            {
                "seed_uid": obj_uid,
                "kind": "objective",
                "label": objective.label,
                "description": objective.description,
                "parent_seed_uid": None,
                "position": position,
            }
        )
        position += 1
        for criterion in objective.criteria:
            rows.append(
                {
                    "seed_uid": _uid("seed"),
                    "kind": "criterion",
                    "label": criterion,
                    "parent_seed_uid": obj_uid,
                    "position": position,
                }
            )
            position += 1
    for criterion in body.criteria:
        rows.append(
            {
                "seed_uid": _uid("seed"),
                "kind": "criterion",
                "label": criterion,
                "parent_seed_uid": None,
                "position": position,
            }
        )
        position += 1
    return rows


def _seeds_to_nested(seeds: list[Any]) -> dict[str, Any]:
    """Reshape stored flat seeds back into the nested UI form for GET responses."""
    objectives: list[dict[str, Any]] = []
    by_uid: dict[str, dict[str, Any]] = {}
    for seed in seeds:
        if seed.kind == "objective":
            entry = {
                "seed_uid": seed.seed_uid,
                "label": seed.label,
                "description": seed.description,
                "criteria": [],
            }
            by_uid[seed.seed_uid] = entry
            objectives.append(entry)
    unparented: list[dict[str, Any]] = []
    for seed in seeds:
        if seed.kind != "criterion":
            continue
        item = {"seed_uid": seed.seed_uid, "label": seed.label}
        parent = by_uid.get(seed.parent_seed_uid) if seed.parent_seed_uid else None
        if parent is not None:
            parent["criteria"].append(item)
        else:
            unparented.append(item)
    return {"objectives": objectives, "criteria": unparented}


@router.get("/{run_slug}/modules/{module_id}/objective-seeds")
async def get_objective_seeds(
    run_slug: str,
    module_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module not found")
    seeds = await repo.list_objective_seeds(module_id=module_id)
    return _seeds_to_nested(seeds)


@router.put("/{run_slug}/modules/{module_id}/objective-seeds")
async def set_objective_seeds(
    run_slug: str,
    module_id: int,
    body: ObjectiveSeedsRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module not found")
    seeds = await repo.replace_objective_seeds(
        course_run_id=run.id,
        module_id=module_id,
        rows=_seeds_request_to_rows(body),
    )
    return _seeds_to_nested(seeds)


@router.post("/{run_slug}/materials", status_code=201)
async def create_material(
    run_slug: str,
    body: MaterialRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    await _check_module(repo, run.id, body.module_id)
    material = await repo.create_material(
        material_uid=_uid("material"),
        course_run_id=run.id,
        **body.model_dump(),
    )
    return _dump(material)


@router.get("/{run_slug}/materials")
async def list_materials(
    run_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    return [_dump(item) for item in await repo.list_materials(run.id)]


@router.get("/{run_slug}/materials/{material_id}")
async def get_material(
    run_slug: str,
    material_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    material = await repo.get_material(material_id)
    if material is None or material.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Material not found")
    return _dump(material)


@router.put("/{run_slug}/materials/{material_id}")
async def update_material(
    run_slug: str,
    material_id: int,
    body: MaterialUpdateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    material = await repo.get_material(material_id)
    if material is None or material.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Material not found")
    fields = body.model_dump(exclude_unset=True)
    await _check_module(repo, run.id, fields.get("module_id"))
    return _dump(await repo.update_material(material_id, **fields))


@router.delete("/{run_slug}/materials/{material_id}", status_code=204)
async def delete_material(
    run_slug: str,
    material_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    material = await repo.get_material(material_id)
    if material is None or material.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Material not found")
    await repo.delete_material(material_id)


_ASSIGNMENT_DATE_FIELDS = ("release_at", "due_at", "solution_visible_from")


def _normalize_assignment_dates(fields: dict[str, Any], tz_name: str | None) -> dict[str, Any]:
    """Store assignment dates as offset-bearing ISO in the run's timezone, or 422."""
    for name in _ASSIGNMENT_DATE_FIELDS:
        if name not in fields:
            continue
        try:
            fields[name] = normalize_schedule_timestamp(fields[name], tz_name or "UTC")
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"{name}: expected an ISO date-time such as 2026-09-28T23:59, "
                f"got {fields[name]!r}",
            ) from exc
    return fields


@router.post("/{run_slug}/assignments", status_code=201)
async def create_assignment(
    run_slug: str,
    body: AssignmentRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    await _check_module(repo, run.id, body.module_id)
    assignment = await repo.create_assignment(
        assignment_uid=_uid("assignment"),
        course_run_id=run.id,
        **_normalize_assignment_dates(body.model_dump(), run.timezone),
    )
    return _dump(assignment)


@router.get("/{run_slug}/assignments")
async def list_assignments(
    run_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    return [_dump(item) for item in await repo.list_assignments(run.id)]


@router.get("/{run_slug}/assignments/{assignment_id:int}")
async def get_assignment(
    run_slug: str,
    assignment_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    assignment = await repo.get_assignment(assignment_id)
    if assignment is None or assignment.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Assignment not found")
    return _dump(assignment)


@router.put("/{run_slug}/assignments/{assignment_id:int}")
async def update_assignment(
    run_slug: str,
    assignment_id: int,
    body: AssignmentUpdateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    assignment = await repo.get_assignment(assignment_id)
    if assignment is None or assignment.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Assignment not found")
    fields = _normalize_assignment_dates(body.model_dump(exclude_unset=True), run.timezone)
    await _check_module(repo, run.id, fields.get("module_id"))
    updated = await repo.update_assignment(assignment_id, **fields)
    # Tells the form to offer a re-index. The mentor keeps the old digest until
    # the manager accepts, since most text edits are too small to be worth one.
    digests = await repo.list_assignment_digests(assignment_id)
    return {
        **_dump(updated),
        "index_stale": any(digest_is_stale(d, updated) for d in digests),
    }


@router.delete("/{run_slug}/assignments/{assignment_id:int}", status_code=204)
async def delete_assignment(
    run_slug: str,
    assignment_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    assignment = await repo.get_assignment(assignment_id)
    if assignment is None or assignment.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Assignment not found")
    await repo.delete_assignment(assignment_id)


@router.get("/{run_slug}/assignments/{assignment_slug}/context")
async def get_assignment_context(
    run_slug: str,
    assignment_slug: str,
    request: Request,
    at: Annotated[str | None, Query()] = None,
    user: User = Depends(require_auth),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    assignment = await repo.get_assignment_by_slug(run.id, assignment_slug)
    if assignment is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    # `at` is a manager-only preview: honoring it for students would let them
    # time-travel past solution_visible_from and read locked solutions.
    at_dt = _parse_at(at if user.role == "manager" else None)
    visible, reason = is_window_visible(
        status=assignment.status,
        available_from=assignment.release_at,
        available_until=None,
        archived_at=assignment.archived_at,
        now=at_dt,
    )
    gated = await repo.get_assignment_for_student(assignment.id, now=at_dt)
    assert gated is not None
    data = _dump(gated)
    data.update(
        {
            "visible": visible,
            "visibility_reason": reason,
            "solution_visible": data["solution_body"] is not None,
            "solution_locked_reason": _solution_locked_reason(assignment, at_dt),
        }
    )
    return data


@router.get("/{run_slug}/assignments/{assignment_slug}/debug")
async def get_assignment_debug(
    run_slug: str,
    assignment_slug: str,
    request: Request,
    at: Annotated[str | None, Query()] = None,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    assignment = await repo.get_assignment_by_slug(run.id, assignment_slug)
    if assignment is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    at_dt = _parse_at(at)
    data = _dump(assignment)
    data.update(
        {
            "solution_visible": assignment_solution_visible(assignment.solution_visible_from, at_dt),
            "solution_locked_reason": _solution_locked_reason(assignment, at_dt),
        }
    )
    return data


class AssignmentDigestUpdateRequest(BaseModel):
    overview: str | None = None
    assessed_objective_slugs: list[Annotated[str, Field(max_length=120)]] | None = None
    sections: list[dict[str, Any]] | None = None
    status: str | None = None


def _digest_dump(digest: Any, assignment: CourseAssignment | None = None) -> dict[str, Any]:
    return {
        "stale": assignment is not None and digest_is_stale(digest, assignment),
        "digest_uid": digest.digest_uid,
        "assignment_id": digest.assignment_id,
        "target": digest.target,
        "overview": digest.overview,
        "assessed_objective_slugs": digest.assessed_objective_slugs,
        "sections": digest.sections,
        "status": digest.status,
        "audit_log_id": digest.audit_log_id,
        "created_at": digest.created_at,
        "updated_at": digest.updated_at,
    }


async def _assignment_or_404(repo: CourseRepository, course_run_id: int, assignment_slug: str):
    assignment = await repo.get_assignment_by_slug(course_run_id, assignment_slug)
    if assignment is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    return assignment


@router.post("/{run_slug}/assignments/{assignment_slug}/index", status_code=201)
async def trigger_assignment_indexing(
    run_slug: str,
    assignment_slug: str,
    request: Request,
    user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    assignment = await _assignment_or_404(repo, run.id, assignment_slug)
    try:
        created = await _assignment_digest_service(request).index_assignment(
            course_run_slug=run.slug,
            assignment_slug=assignment_slug,
            triggered_by_user_id=user.id,
        )
    except AssignmentDigestAlreadyRunning as exc:
        raise HTTPException(
            status_code=409,
            detail={"already_running": True, "message": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [_digest_dump(d, assignment) for d in created]


@router.get("/{run_slug}/assignments/{assignment_slug}/digests")
async def list_assignment_digests(
    run_slug: str,
    assignment_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    assignment = await _assignment_or_404(repo, run.id, assignment_slug)
    return [_digest_dump(d, assignment) for d in await repo.list_assignment_digests(assignment.id)]


async def _digest_by_uid_or_404(repo: CourseRepository, course_run_id: int, digest_uid: str):
    digest = await repo.get_assignment_digest_by_uid(digest_uid)
    if digest is None:
        raise HTTPException(status_code=404, detail="Assignment digest not found")
    assignment = await repo.get_assignment(digest.assignment_id)
    if assignment is None or assignment.course_run_id != course_run_id:
        raise HTTPException(status_code=404, detail="Assignment digest not found")
    return digest


@router.patch("/{run_slug}/assignment-digests/{digest_uid}")
async def update_assignment_digest_row(
    run_slug: str,
    digest_uid: str,
    body: AssignmentDigestUpdateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    digest = await _digest_by_uid_or_404(repo, run.id, digest_uid)
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=422, detail="No fields to update")
    if "status" in fields and fields["status"] not in ("draft", "approved", "flagged"):
        raise HTTPException(status_code=422, detail="Invalid status")
    updated = await repo.update_assignment_digest(digest.id, **fields)
    return _digest_dump(updated, await repo.get_assignment(digest.assignment_id))


@router.delete("/{run_slug}/assignment-digests/{digest_uid}", status_code=204)
async def delete_assignment_digest_row(
    run_slug: str,
    digest_uid: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    digest = await _digest_by_uid_or_404(repo, run.id, digest_uid)
    await repo.delete_assignment_digest(digest.id)


@router.post("/{run_slug}/objectives", status_code=201)
async def create_objective(
    run_slug: str,
    body: ObjectiveRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    await _check_module(repo, run.id, body.module_id)
    fields = body.model_dump()
    new_criteria = _require_criteria(fields.pop("criteria", None))
    objective = await repo.create_objective(
        objective_uid=_uid("objective"),
        course_run_id=run.id,
        **fields,
    )
    for position, item in enumerate(new_criteria):
        await repo.create_criterion(
            objective.id,
            position=position,
            label=item["label"],
            verb=item.get("verb", DEFAULT_VERB),
        )
    return _dump(objective)


@router.get("/{run_slug}/objectives")
async def list_objectives(
    run_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    return [_dump(item) for item in await repo.list_objectives(run.id)]


@router.get("/{run_slug}/objectives/{objective_id}")
async def get_objective(
    run_slug: str,
    objective_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    objective = await repo.get_objective(objective_id)
    if objective is None or objective.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Objective not found")
    return _dump(objective)


@router.put("/{run_slug}/objectives/{objective_id}")
async def update_objective(
    run_slug: str,
    objective_id: int,
    body: ObjectiveUpdateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    objective = await repo.get_objective(objective_id)
    if objective is None or objective.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Objective not found")
    fields = body.model_dump(exclude_unset=True)
    new_criteria = fields.pop("criteria", None)
    await _check_module(repo, run.id, fields.get("module_id"))
    if fields:
        updated = await repo.update_objective(objective_id, **fields)
    else:
        updated = objective
    pruned: list[dict[str, Any]] = []
    resettled = 0
    if new_criteria is not None:
        change = await _reconcile_criteria(
            repo, objective_id, _require_criteria(new_criteria)
        )
        pruned = await _prune_deleted_criteria_from_exercises(
            _exercise_repo(request), run.id, change.removed_uids
        )
        await _resettle_students_after_criterion_deletion(
            request, run.id, objective_id, change.affected_user_ids
        )
        resettled = len(change.affected_user_ids)
    payload = _dump(updated)
    # What the edit destroyed beyond the objective itself. Both are consequences a
    # manager would not predict from "I reworded my rubric": an exercise can stop
    # targeting the objective, and deleting a criterion deletes the evidence students
    # recorded against it.
    payload["pruned_exercises"] = pruned
    payload["resettled_students"] = resettled
    return payload


_NO_CRITERIA_DETAIL = (
    "An objective must define at least one mastery criterion. The criteria are the "
    "objective's rubric — without them MIRA has nothing to grade against."
)


def _require_criteria(criteria: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Validate a criteria payload, raising 422 unless it has >=1 non-blank label.

    The single chokepoint enforcing the "every objective has a rubric" invariant on
    the create / update / candidate-approval write paths."""
    valid = [
        c for c in (criteria or [])
        if isinstance(c, dict) and (c.get("label") or "").strip()
    ]
    if not valid:
        raise HTTPException(status_code=422, detail=_NO_CRITERIA_DETAIL)
    return valid


@dataclass(frozen=True)
class _CriteriaChange:
    """What a criteria edit destroyed, and therefore who has to be cleaned up after.

    ``affected_user_ids`` is captured *before* the delete — once the evidence is gone
    there is no way to find the students whose roll-up it was holding up.
    """

    removed_uids: set[str]
    affected_user_ids: set[str]


async def _reconcile_criteria(
    repo: "CourseRepository", objective_id: int, payload: list[dict[str, Any]]
) -> _CriteriaChange:
    """Apply an edited criteria list, preserving the identity of every criterion that
    survives the edit.

    A ``criterion_uid`` is the objective's rubric identity everywhere else in MIRA:
    exercises target criteria by uid, evidence rows and mastery states hang off the
    row, module-review suppressions hash it. So this reconciles **by uid** — a matched
    criterion is updated in place, an unmatched payload item is created, and only a
    criterion the payload no longer mentions is deleted. Rewording one criterion
    therefore leaves its siblings bit-for-bit untouched.

    A payload item with no uid falls back to matching on its label, so a client that
    predates the uid round-trip still edits in place rather than churning the whole
    list. A uid that names no criterion *of this objective* (stale, or belonging to
    another objective) is treated as new rather than re-keying someone else's row.

    Returns the uids of the criteria actually deleted, so the caller can prune them out
    of the exercises that target them (``_prune_deleted_criteria_from_exercises``).
    """
    existing = await repo.list_criteria_for_objective(objective_id)
    by_uid = {c.criterion_uid: c for c in existing}

    matched: dict[int, Any] = {}
    claimed: set[int] = set()
    for idx, item in enumerate(payload):
        uid = item.get("criterion_uid")
        current = by_uid.get(uid) if isinstance(uid, str) and uid else None
        if current is not None and current.id not in claimed:
            matched[idx] = current
            claimed.add(current.id)

    by_label: dict[str, Any] = {}
    for criterion in existing:
        if criterion.id not in claimed:
            by_label.setdefault(criterion.label, criterion)
    for idx, item in enumerate(payload):
        if idx in matched or item.get("criterion_uid"):
            continue
        current = by_label.get(item["label"])
        if current is not None and current.id not in claimed:
            matched[idx] = current
            claimed.add(current.id)

    # Removals first, so a survivor can be reordered into a freed position.
    doomed = [c for c in existing if c.id not in claimed]
    affected_user_ids = set(
        await repo.user_ids_with_criterion_evidence([c.id for c in doomed])
    )
    removed_uids = {c.criterion_uid for c in doomed}
    for criterion in doomed:
        await repo.delete_criterion(criterion.id)

    # New rows land past every surviving position; the final reorder puts the whole
    # list in payload order (it owns the two-phase dance around UNIQUE(objective, pos)).
    next_position = max((c.position for c in existing if c.id in claimed), default=-1) + 1
    ordered_ids: list[int] = []
    for idx, item in enumerate(payload):
        verb = normalize_verb(item.get("verb"))
        current = matched.get(idx)
        if current is None:
            created = await repo.create_criterion(
                objective_id, position=next_position, label=item["label"], verb=verb
            )
            next_position += 1
            ordered_ids.append(created.id)
            continue
        changes: dict[str, str] = {}
        if item["label"] != current.label:
            changes["label"] = item["label"]
        if verb != current.verb:
            changes["verb"] = verb
        if changes:
            await repo.update_criterion(current.id, **changes)
        ordered_ids.append(current.id)

    await repo.reorder_criteria(objective_id, ordered_ids)
    return _CriteriaChange(
        removed_uids=removed_uids, affected_user_ids=affected_user_ids
    )


async def _resettle_students_after_criterion_deletion(
    request: Request, course_run_id: int, objective_id: int, user_ids: set[str]
) -> None:
    """Recompute the cached objective roll-up for everyone who held evidence on a
    criterion this edit deleted.

    ``student_objective_states`` is a cache that only the evidence pipeline refreshes,
    and no future session produces evidence for a criterion that no longer exists — so
    without this the row keeps reporting a status derived from the deleted criterion
    forever. That is the exact trap deleting the criterion was meant to spring the
    student from: an objective stuck below mastery on a line nobody can move.
    """
    if not user_ids:
        return
    service = getattr(request.app.state, "learning_state_service", None)
    if service is None:
        return
    for user_id in sorted(user_ids):
        await service.resettle_objective(
            user_id=user_id, course_run_id=course_run_id, objective_id=objective_id
        )


async def _prune_deleted_criteria_from_exercises(
    exercise_repo: ExerciseRepository, course_run_id: int, removed_uids: set[str]
) -> list[dict[str, Any]]:
    """Strip deleted criterion uids out of every exercise in the run that names them.

    Without this an exercise keeps targeting a criterion that no longer exists, and
    nothing downstream can tell that dead uid from one the manager deliberately left
    out: the picker counts it, coverage counts it, and the summarizer silently scores
    an empty rubric. Scoped to the run — uids are globally unique, but reaching into
    another course to rewrite its exercises is not what the manager asked for.

    Returns one entry per exercise touched, naming any objective it stopped targeting.
    """
    touched: list[dict[str, Any]] = []
    for ex, prune in await _exercises_affected_by_criterion_removal(
        exercise_repo, course_run_id, removed_uids
    ):
        await exercise_repo.update(ex.id, **prune.fields)
        touched.append({
            "id": ex.id,
            "title": ex.title,
            "unlinked_objective_slugs": prune.unlinked_slugs,
        })
    return touched


async def _exercises_affected_by_criterion_removal(
    exercise_repo: ExerciseRepository, course_run_id: int, removed_uids: set[str]
) -> list[tuple[Any, Any]]:
    """Which of the run's exercises would change, and how — without writing anything.

    Shared by the sweep and the delete-impact preview, so the confirmation a manager
    sees is computed by the same code that will act on it, not a second estimate of it.
    """
    if not removed_uids:
        return []
    affected: list[tuple[Any, Any]] = []
    for ex in await exercise_repo.list_by_course_run(course_run_id):
        prune = prune_exercise_targeting(
            objective_ids_json=ex.objective_ids_json,
            objective_criteria_uids_json=ex.objective_criteria_uids_json,
            completion_criterion_uids_json=ex.completion_criterion_uids_json,
            ta_topics_json=ex.ta_topics_json,
            removed_uids=removed_uids,
        )
        if prune is not None:
            affected.append((ex, prune))
    return affected


@router.get("/{run_slug}/objectives/{objective_id}/criteria-delete-impact")
async def criteria_delete_impact(
    run_slug: str,
    objective_id: int,
    request: Request,
    criterion_uids: Annotated[list[str] | None, Query()] = None,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    """What saving this objective would destroy, if it drops these criteria.

    Deleting a criterion deletes the evidence students recorded against it and can
    leave an exercise targeting nothing — irreversible, and invisible from the edit
    form, which is why the manager is asked first. Uids that name no criterion *of
    this objective* are ignored rather than rejected: the form diffs its own rows, so a
    stale one is a no-op, not an error worth blocking the dialog on.
    """
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    objective = await repo.get_objective(objective_id)
    if objective is None or objective.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Objective not found")
    wanted = set(criterion_uids or [])
    doomed = [
        c for c in await repo.list_criteria_for_objective(objective_id)
        if c.criterion_uid in wanted
    ]
    affected = await _exercises_affected_by_criterion_removal(
        _exercise_repo(request), run.id, {c.criterion_uid for c in doomed}
    )
    unlinked = [ex for ex, prune in affected if prune.unlinked_slugs]
    return {
        "students": len(
            await repo.user_ids_with_criterion_evidence([c.id for c in doomed])
        ),
        "exercises": len(affected),
        "unlinked_exercises": len(unlinked),
        "unlinked_exercise_titles": [ex.title for ex in unlinked],
    }


@router.get("/{run_slug}/objectives/{objective_id}/criteria")
async def list_objective_criteria(
    run_slug: str,
    objective_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    objective = await repo.get_objective(objective_id)
    if objective is None or objective.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Objective not found")
    return [_dump(c) for c in await repo.list_criteria_for_objective(objective_id)]


@router.delete("/{run_slug}/objectives/{objective_id}", status_code=204)
async def delete_objective(
    run_slug: str,
    objective_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    objective = await repo.get_objective(objective_id)
    if objective is None or objective.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Objective not found")
    await repo.delete_objective(objective_id)


@router.get("/{run_slug}/objective-candidates")
async def list_objective_candidates(
    run_slug: str,
    request: Request,
    module_id: Annotated[int | None, Query()] = None,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    if module_id is not None:
        await _check_module(repo, run.id, module_id)
    return [
        _dump_candidate(item)
        for item in await repo.list_objective_candidates(
            course_run_id=run.id,
            module_id=module_id,
        )
    ]


@router.get("/{run_slug}/objective-candidates/findings")
async def list_objective_candidate_findings(
    run_slug: str,
    request: Request,
    module_id: Annotated[int | None, Query()] = None,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    """Return reconciliation findings from the most recent extraction audit log per module."""
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    if module_id is not None:
        await _check_module(repo, run.id, module_id)
    candidates = await repo.list_objective_candidates(
        course_run_id=run.id, module_id=module_id
    )
    seen_audit_ids: set[int] = set()
    findings: list[dict[str, Any]] = []
    for candidate in candidates:
        if candidate.audit_log_id is None or candidate.audit_log_id in seen_audit_ids:
            continue
        seen_audit_ids.add(candidate.audit_log_id)
        audit = await _audit_repo(request).get_log(candidate.audit_log_id)
        if audit is None or not audit.parsed_output_json:
            continue
        for finding in audit.parsed_output_json.get("reconciliation", []) or []:
            # `instructor_objective_subsumed` records that an instructor objective was
            # adequately covered but folded into another unified objective — MIRA keeps it
            # in the audit log but does not surface it as a manager-facing flag.
            if finding.get("kind") == "instructor_objective_subsumed":
                continue
            findings.append({**finding, "audit_log_id": candidate.audit_log_id})
    return findings


@router.put("/{run_slug}/objective-candidates/{candidate_id:int}")
async def update_objective_candidate(
    run_slug: str,
    candidate_id: int,
    body: ObjectiveCandidateUpdateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    candidate = await _candidate_or_404(repo, run.id, candidate_id)
    if candidate.status != "pending":
        raise HTTPException(
            status_code=409,
            detail="Only pending objective candidates can be edited",
        )
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return _dump_candidate(candidate)
    for required_field in ("slug", "label"):
        if fields.get(required_field) is None and required_field in fields:
            raise HTTPException(
                status_code=422,
                detail=f"{required_field} must not be null",
            )
    return _dump_candidate(await repo.update_objective_candidate(candidate.id, **fields))


@router.post("/{run_slug}/objective-candidates/{candidate_id:int}/approve")
async def approve_objective_candidate(
    run_slug: str,
    candidate_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    candidate = await _candidate_or_404(repo, run.id, candidate_id)
    # Every learning objective must carry at least one mastery criterion: the
    # criteria are its rubric, and the test-out / roll-up logic assumes a
    # non-mastered objective always exposes a concrete criterion to assess.
    _require_criteria(candidate.criteria)
    if candidate.module_id is None:
        raise HTTPException(
            status_code=400,
            detail="Candidate has no module; assign it to a module before approving.",
        )
    try:
        objective = await repo.create_objective(
            objective_uid=_uid("objective"),
            course_run_id=run.id,
            module_id=candidate.module_id,
            slug=candidate.slug,
            label=candidate.label,
            description=candidate.description,
            source="extracted_candidate",
            status="approved",
        )
    except aiosqlite.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Objective slug already exists. Rename to a unique slug.",
        ) from exc
    for position, criterion in enumerate(candidate.criteria):
        label = criterion.get("label") if isinstance(criterion, dict) else None
        if not label:
            continue
        verb = criterion.get("verb") if isinstance(criterion, dict) else None
        await repo.create_criterion(
            objective.id,
            position=position,
            label=label,
            verb=verb or DEFAULT_VERB,
        )
    updated = await repo.update_objective_candidate(
        candidate.id,
        status="approved",
        approved_objective_id=objective.id,
    )
    return _dump(updated)


@router.post("/{run_slug}/objective-candidates/{candidate_id:int}/reject")
async def reject_objective_candidate(
    run_slug: str,
    candidate_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    candidate = await _candidate_or_404(repo, run.id, candidate_id)
    return _dump(await repo.update_objective_candidate(candidate.id, status="rejected"))


@router.get("/{run_slug}/objective-candidates/{candidate_id:int}/debug")
async def debug_objective_candidate(
    run_slug: str,
    candidate_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    candidate = await _candidate_or_404(repo, run.id, candidate_id)
    audit_log = None
    if candidate.audit_log_id is not None:
        audit = await _audit_repo(request).get_log(candidate.audit_log_id)
        if audit is not None:
            audit_log = _dump(audit)
    return {"candidate": _dump(candidate), "audit_log": audit_log}


async def _objective_or_404(
    repo: CourseRepository, course_run_id: int, objective_slug: str
):
    objective = await repo.get_objective_by_slug(course_run_id, objective_slug)
    if objective is None or objective.course_run_id != course_run_id:
        raise HTTPException(status_code=404, detail="Objective not found")
    return objective


async def _module_or_404(
    repo: CourseRepository, course_run_id: int, module_slug: str
):
    module = await repo.get_module_by_slug(course_run_id, module_slug)
    if module is None:
        raise HTTPException(status_code=404, detail="Module not found")
    return module


async def _summary_by_uid_or_404(repo: CourseRepository, course_run_id: int, summary_uid: str):
    summary = await repo.get_summary_by_uid(summary_uid)
    if summary is None:
        raise HTTPException(status_code=404, detail="Summary not found")
    objective = await repo.get_objective(summary.objective_id)
    if objective is None or objective.course_run_id != course_run_id:
        raise HTTPException(status_code=404, detail="Summary not found")
    return summary


def _summary_dict(summary, *, material_slug: str | None = None) -> dict[str, Any]:
    data = _dump(summary)
    if material_slug is not None:
        data["source_material_slug"] = material_slug
    return data


async def _span_dicts(repo: CourseRepository, summary) -> list[dict[str, Any]]:
    """Resolved spans for a summary, each carrying the body slice it points at.

    Lets the manager span-review UI show the exact excerpt (plus the match method /
    score) the mentor would receive, without the frontend re-slicing material bodies.
    """
    spans = await repo.list_spans_for_summary(summary.id)
    out: list[dict[str, Any]] = []
    material_cache: dict[int, Any] = {}
    for span in spans:
        if span.source_material_id not in material_cache:
            material_cache[span.source_material_id] = await repo.get_material(
                span.source_material_id
            )
        material = material_cache[span.source_material_id]
        body = material.body if material else ""
        out.append(
            {
                "span_uid": span.span_uid,
                "source_material_slug": material.slug if material else None,
                "start_quote": span.start_quote,
                "end_quote": span.end_quote,
                "span_start": span.span_start,
                "span_end": span.span_end,
                "method": span.method,
                "score": span.score,
                "excerpt": (body or "")[span.span_start : span.span_end],
            }
        )
    return out


async def _attach_material_slug(repo: CourseRepository, summary) -> dict[str, Any]:
    material = await repo.get_material(summary.source_material_id)
    data = _summary_dict(summary, material_slug=material.slug if material else None)
    data["spans"] = await _span_dicts(repo, summary)
    return data


@router.post("/{run_slug}/modules/{module_slug}/material-indexing", status_code=201)
async def trigger_material_indexing(
    run_slug: str,
    module_slug: str,
    request: Request,
    force: Annotated[bool, Query()] = False,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await _module_or_404(repo, run.id, module_slug)

    objectives = [
        o
        for o in await repo.list_objectives(run.id)
        if o.module_id == module.id and o.status == "approved"
    ]
    existing_count = 0
    for objective in objectives:
        existing_count += len(await repo.list_summaries_for_objective(objective.id))
    if existing_count > 0 and not force:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Module already has summaries. Pass ?force=true to replace them.",
                "existing_summary_count": existing_count,
                "force_required": True,
            },
        )

    if force and existing_count > 0:
        for objective in objectives:
            for row in await repo.list_summaries_for_objective(objective.id):
                await repo.delete_summary(row.id)

    try:
        created = await _material_indexing_service(request).index_module(
            course_run_slug=run.slug, module_slug=module.slug
        )
    except MaterialIndexingAlreadyRunning as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "already_running": True,
                "message": "Material indexing is already running for this module.",
            },
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [await _attach_material_slug(repo, summary) for summary in created]


@router.get("/{run_slug}/modules/{module_slug}/summaries")
async def list_module_summaries(
    run_slug: str,
    module_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await _module_or_404(repo, run.id, module_slug)
    objectives = [
        o
        for o in await repo.list_objectives(run.id)
        if o.module_id == module.id
    ]
    out: list[dict[str, Any]] = []
    for objective in objectives:
        rows = await repo.list_summaries_for_objective(objective.id)
        summaries = [await _attach_material_slug(repo, s) for s in rows]
        criteria = await repo.list_criteria_for_objective(objective.id)
        out.append(
            {
                "id": objective.id,
                "slug": objective.slug,
                "label": objective.label,
                "status": objective.status,
                "criteria": [_dump(c) for c in criteria],
                "summaries": summaries,
            }
        )
    return {"module": _dump(module), "objectives": out}


@router.get("/{run_slug}/objectives/{objective_slug}/summaries")
async def list_objective_summaries(
    run_slug: str,
    objective_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    objective = await _objective_or_404(repo, run.id, objective_slug)
    rows = await repo.list_summaries_for_objective(objective.id)
    return [await _attach_material_slug(repo, s) for s in rows]


@router.get("/{run_slug}/summaries/flagged")
async def list_flagged_summaries(
    run_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    rows = await repo.list_flagged_summaries(run.id)
    return [await _attach_material_slug(repo, s) for s in rows]


class SummaryUpdateRequest(BaseModel):
    summary_body: str | None = None
    source_anchor: str | None = None
    support_status: str | None = Field(default=None)
    status: str | None = None


@router.patch("/{run_slug}/summaries/{summary_uid}")
async def update_summary_row(
    run_slug: str,
    summary_uid: str,
    body: SummaryUpdateRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    summary = await _summary_by_uid_or_404(repo, run.id, summary_uid)
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=422, detail="No fields to update")
    if "support_status" in fields and fields["support_status"] not in (
        "supported", "weak", "unsupported"
    ):
        raise HTTPException(status_code=422, detail="Invalid support_status")
    if "status" in fields and fields["status"] not in ("draft", "approved", "flagged"):
        raise HTTPException(status_code=422, detail="Invalid status")
    updated = await repo.update_summary(summary.id, **fields)
    audit_log_id = updated.audit_log_id
    response = await _attach_material_slug(repo, updated)
    if audit_log_id is not None:
        response["audit_log_id"] = audit_log_id
    return response


@router.post("/{run_slug}/objectives/{objective_slug}/reindex", status_code=201)
async def reindex_objective(
    run_slug: str,
    objective_slug: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    await _objective_or_404(repo, run.id, objective_slug)
    try:
        created = await _material_indexing_service(request).reindex_objective(
            course_run_slug=run.slug, objective_slug=objective_slug
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [await _attach_material_slug(repo, summary) for summary in created]


@router.delete("/{run_slug}/summaries/{summary_uid}", status_code=204)
async def delete_summary_row(
    run_slug: str,
    summary_uid: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    summary = await _summary_by_uid_or_404(repo, run.id, summary_uid)
    await repo.delete_summary(summary.id)


@router.delete(
    "/{run_slug}/summaries/{summary_uid}/spans/{span_uid}", status_code=204
)
async def delete_summary_span(
    run_slug: str,
    summary_uid: str,
    span_uid: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    """Drop a single resolved span the indexer anchored wrongly (manager review)."""
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    summary = await _summary_by_uid_or_404(repo, run.id, summary_uid)
    span = next(
        (s for s in await repo.list_spans_for_summary(summary.id) if s.span_uid == span_uid),
        None,
    )
    if span is None:
        raise HTTPException(status_code=404, detail="Span not found")
    await repo.delete_span(span.id)


@router.get("/{run_slug}/debug/visibility")
async def debug_visibility(
    run_slug: str,
    request: Request,
    at: Annotated[str | None, Query()] = None,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    at_dt = _parse_at(at)
    preview = await repo.preview_visibility(run.id, now=at_dt)
    assignments = []
    for item in preview.assignments:
        assignment = item.record
        assignments.append(
            {
                "record": _dump(assignment),
                "visible": item.visible,
                "reason": item.reason,
                "solution_visible": assignment_solution_visible(assignment.solution_visible_from, at_dt),
                "solution_locked_reason": _solution_locked_reason(assignment, at_dt),
                "solution_body": assignment.solution_body,
            }
        )
    return {
        "run": _dump(run),
        "at": at_dt.isoformat(),
        "materials": [
            {"record": _dump(item.record), "visible": item.visible, "reason": item.reason}
            for item in preview.materials
        ],
        "assignments": assignments,
    }


@router.get("/{run_slug}/debug/mentor-tools")
async def debug_mentor_tools(
    run_slug: str,
    request: Request,
    user_id: Annotated[str | None, Query()] = None,
    assignment_slug: Annotated[str | None, Query()] = None,
    objective_id: Annotated[int | None, Query()] = None,
    at: Annotated[str | None, Query()] = None,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    at_dt = _parse_at(at)
    result: dict[str, Any] = {
        "run": _dump(run),
        "at": at_dt.isoformat(),
        "course_context": await build_current_course_context(
            course_repo=repo,
            course_run_slug=run.slug,
            at=at_dt,
        ),
    }
    if assignment_slug:
        # Mirrors what the mentor's tool returns, locked solution included.
        result["assignment_context"] = await build_assignment_context(
            course_repo=repo,
            course_run_slug=run.slug,
            assignment_slug=assignment_slug,
            at=at_dt,
            for_mentor=True,
        )
    if user_id:
        service = _learning_state_service(request)
        result["initial_learning_brief_preview"] = await service.learning_brief(
            user_id=user_id,
            course_run_id=run.id,
        )
        if objective_id is not None:
            result["objective_history"] = await service.objective_history(
                user_id=user_id,
                objective_id=objective_id,
            )
    return result


# ============================================================================
# Module reviews
#
# Manager-facing REST surface for the AI module-review feature (design §8). The
# trigger route delegates to ``ModuleReviewService`` (spawns a background run);
# everything else reads/writes the ``module_review_*`` tables via the repository.
# The apply endpoint is session 05 — not implemented here.
# ============================================================================

_SEVERITY_KEYS = ("high", "medium", "low")
_STATE_KEYS = ("open", "applied", "resolved", "accepted", "suppressed")


def _flatten_counts(counts: dict[str, dict[str, int]]) -> dict[str, int]:
    """Flatten the repository's ``{severity: {...}, state: {...}}`` counts into one flat
    dict with every severity + state key present (defaulting to 0) for the history UI."""
    severity = counts.get("severity", {})
    state = counts.get("state", {})
    result = {key: severity.get(key, 0) for key in _SEVERITY_KEYS}
    result.update({key: state.get(key, 0) for key in _STATE_KEYS})
    return result


def _dump_review(review: Any) -> dict[str, Any]:
    # ``check_status`` is already parsed to a dict on the dataclass; asdict passes it through.
    return _dump(review)


def _review_summary(review: Any, counts: dict[str, int]) -> dict[str, Any]:
    data = _dump_review(review)
    data["counts"] = counts
    return data


def _dump_finding(finding: Any, existing_uids: set[str]) -> dict[str, Any]:
    """Dump a finding, annotating each entity ref with ``exists`` (whether its uid still
    resolves against the current run data). Entity refs are uid+label snapshots, so the
    report stays readable after an entity is deleted — the UI renders a "(deleted)" chip."""
    data = _dump(finding)
    data["entity_refs"] = [
        {**ref, "exists": ref.get("uid") in existing_uids}
        for ref in finding.entity_refs
    ]
    return data


async def _existing_entity_uids(
    repo: CourseRepository, exercise_repo: ExerciseRepository, run: Any
) -> set[str]:
    """All external uids currently live in the run (objectives, criteria, materials,
    exercises, modules) — the resolution set for a finding's ``exists`` annotation."""
    uids: set[str] = set()
    for module in await repo.list_modules(run.id):
        uids.add(module.module_uid)
    for obj in await repo.list_objectives(run.id):
        uids.add(obj.objective_uid)
        for crit in await repo.list_criteria_for_objective(obj.id):
            uids.add(crit.criterion_uid)
    for material in await repo.list_materials(run.id):
        uids.add(material.material_uid)
    for exercise in await exercise_repo.list_by_course_run(run.id):
        if exercise.exercise_uid:
            uids.add(exercise.exercise_uid)
    return uids


async def _module_by_id_or_404(repo: CourseRepository, run: Any, module_id: int) -> Any:
    module = await repo.get_module(module_id)
    if module is None or module.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module not found")
    return module


async def _review_or_404(
    review_repo: ModuleReviewRepository, run: Any, review_id: int
) -> Any:
    review = await review_repo.get_review(review_id)
    if review is None or review.course_run_id != run.id:
        raise HTTPException(status_code=404, detail="Module review not found")
    return review


@router.post("/{run_slug}/modules/{module_id}/reviews", status_code=202)
async def trigger_module_review(
    run_slug: str,
    module_id: int,
    request: Request,
    user: User = Depends(require_role("manager")),
) -> Any:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await _module_by_id_or_404(repo, run, module_id)
    try:
        review = await _module_review_service(request).start_review(
            course_run_slug=run.slug,
            module_id=module.id,
            triggered_by_user_id=user.id,
        )
    except ModuleReviewAlreadyRunning as exc:
        return JSONResponse(
            status_code=409,
            content={"already_running": True, "message": str(exc)},
        )
    return JSONResponse(
        status_code=202,
        content=_review_summary(review, _flatten_counts({})),
    )


@router.get("/{run_slug}/modules/{module_id}/reviews")
async def list_module_reviews(
    run_slug: str,
    module_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await _module_by_id_or_404(repo, run, module_id)
    review_repo = _module_review_repo(request)
    result: list[dict[str, Any]] = []
    for review in await review_repo.list_reviews_for_module(module.id):
        counts = await review_repo.count_findings_for_review(review.id)
        result.append(_review_summary(review, _flatten_counts(counts)))
    return result


@router.get("/{run_slug}/module-reviews/{review_id}")
async def get_module_review(
    run_slug: str,
    review_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    review_repo = _module_review_repo(request)
    review = await _review_or_404(review_repo, run, review_id)
    findings = await review_repo.list_findings_for_review(review.id)
    existing = await _existing_entity_uids(repo, _exercise_repo(request), run)
    data = _dump_review(review)
    data["findings"] = [_dump_finding(finding, existing) for finding in findings]
    data["suppressed_count"] = sum(1 for f in findings if f.state == "suppressed")
    return data


@router.delete("/{run_slug}/module-reviews/{review_id}", status_code=204)
async def delete_module_review(
    run_slug: str,
    review_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    review_repo = _module_review_repo(request)
    review = await _review_or_404(review_repo, run, review_id)
    if review.status == "running":
        raise HTTPException(status_code=409, detail="A running review cannot be deleted.")
    await review_repo.delete_review(review.id)


@router.get("/{run_slug}/module-reviews/{review_id}/export.md")
async def export_module_review(
    run_slug: str,
    review_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> Response:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    review_repo = _module_review_repo(request)
    review = await _review_or_404(review_repo, run, review_id)
    module = await _module_by_id_or_404(repo, run, review.module_id)
    findings = await review_repo.list_findings_for_review(review.id)
    suppressions = await review_repo.list_suppressions_for_module(module.id)
    markdown = render_review_markdown(review, findings, module, run, suppressions)
    # Filename dates the export by the review's start (design §11).
    date = (review.started_at or "")[:10] or "unknown"
    filename = f"module-review-{module.slug}-{date}.md"
    return Response(
        content=markdown,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _load_finding(
    request: Request, run_slug: str, review_id: int, finding_id: int
) -> tuple[CourseRepository, ModuleReviewRepository, Any, Any, Any]:
    """Resolve run -> review -> finding, 404ing on any mismatch. Returns the pieces the
    state-transition routes need (repos, run, review, finding)."""
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    review_repo = _module_review_repo(request)
    review = await _review_or_404(review_repo, run, review_id)
    finding = await review_repo.get_finding(finding_id)
    if finding is None or finding.review_id != review.id:
        raise HTTPException(status_code=404, detail="Finding not found for review")
    return repo, review_repo, run, review, finding


async def _finding_response(
    repo: CourseRepository, request: Request, run: Any, finding: Any
) -> dict[str, Any]:
    existing = await _existing_entity_uids(repo, _exercise_repo(request), run)
    return _dump_finding(finding, existing)


@router.post("/{run_slug}/module-reviews/{review_id}/findings/{finding_id}/resolve")
async def resolve_finding(
    run_slug: str,
    review_id: int,
    finding_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo, review_repo, run, _review, finding = await _load_finding(
        request, run_slug, review_id, finding_id
    )
    if finding.state == "applied":
        raise HTTPException(status_code=409, detail="An applied finding cannot be changed.")
    updated = await review_repo.update_finding_state(finding.id, "resolved")
    return await _finding_response(repo, request, run, updated)


@router.post("/{run_slug}/module-reviews/{review_id}/findings/{finding_id}/accept")
async def accept_finding(
    run_slug: str,
    review_id: int,
    finding_id: int,
    request: Request,
    user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo, review_repo, run, review, finding = await _load_finding(
        request, run_slug, review_id, finding_id
    )
    if finding.state == "applied":
        raise HTTPException(status_code=409, detail="An applied finding cannot be changed.")
    # Accept = dismiss AND suppress future matches for this module (upsert by fingerprint).
    await review_repo.create_suppression(
        module_id=review.module_id,
        fingerprint=finding.fingerprint,
        check_code=finding.check_code,
        title=finding.title,
        source_finding_uid=finding.finding_uid,
        created_by_user_id=user.id,
    )
    updated = await review_repo.update_finding_state(finding.id, "accepted")
    return await _finding_response(repo, request, run, updated)


@router.post("/{run_slug}/module-reviews/{review_id}/findings/{finding_id}/reopen")
async def reopen_finding(
    run_slug: str,
    review_id: int,
    finding_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict[str, Any]:
    repo, review_repo, run, review, finding = await _load_finding(
        request, run_slug, review_id, finding_id
    )
    if finding.state == "applied":
        raise HTTPException(status_code=409, detail="An applied finding cannot be changed.")
    # Reopening an accepted/suppressed finding removes the suppression it created/matched.
    if finding.state in ("accepted", "suppressed"):
        await review_repo.delete_suppression_by_fingerprint(
            review.module_id, finding.fingerprint
        )
    updated = await review_repo.update_finding_state(finding.id, "open")
    return await _finding_response(repo, request, run, updated)


@router.post("/{run_slug}/module-reviews/{review_id}/findings/{finding_id}/apply")
async def apply_finding(
    run_slug: str,
    review_id: int,
    finding_id: int,
    request: Request,
    user: User = Depends(require_role("manager")),
) -> Any:
    """Apply a finding's machine fix after re-validating its preconditions (design §7/§8).

    The fix payload embeds ``expected_*`` snapshots from review time; the handler re-resolves
    entities by uid and refuses with 409 ``precondition_failed`` if the module drifted since
    — the finding is left untouched. Applying from ``resolved``/``accepted``/``suppressed`` is
    allowed (the manager changed their mind); an accepted/suppressed finding's suppression is
    removed on success.
    """
    repo, review_repo, run, review, finding = await _load_finding(
        request, run_slug, review_id, finding_id
    )
    if not finding.fix_kind:
        raise HTTPException(
            status_code=400, detail="This finding has no machine-applicable fix."
        )
    if finding.state == "applied":
        return JSONResponse(status_code=409, content={"code": "already_applied"})
    handler = FIX_HANDLERS.get(finding.fix_kind)
    if handler is None:
        raise HTTPException(
            status_code=400, detail=f"Unknown fix kind “{finding.fix_kind}”."
        )
    ctx = FixContext(
        course_repo=repo,
        exercise_repo=_exercise_repo(request),
        run=run,
        module=await repo.get_module(review.module_id),
        user_id=user.id,
    )
    try:
        result = await handler(ctx, finding.fix_payload or {})
    except FixPreconditionError as exc:
        return JSONResponse(
            status_code=409,
            content={"code": "precondition_failed", "reason": str(exc)},
        )
    # Applying a finding the manager had accepted/suppressed removes that suppression.
    if finding.state in ("accepted", "suppressed"):
        await review_repo.delete_suppression_by_fingerprint(
            review.module_id, finding.fingerprint
        )
    updated = await review_repo.update_finding_state(
        finding.id, "applied", applied_result=result
    )
    return {
        "finding": await _finding_response(repo, request, run, updated),
        "result": result,
    }


@router.get("/{run_slug}/modules/{module_id}/review-suppressions")
async def list_review_suppressions(
    run_slug: str,
    module_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[dict[str, Any]]:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await _module_by_id_or_404(repo, run, module_id)
    review_repo = _module_review_repo(request)
    return [_dump(s) for s in await review_repo.list_suppressions_for_module(module.id)]


@router.delete(
    "/{run_slug}/modules/{module_id}/review-suppressions/{suppression_id}",
    status_code=204,
)
async def delete_review_suppression(
    run_slug: str,
    module_id: int,
    suppression_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _repo(request)
    run = await _run_or_404(repo, run_slug)
    module = await _module_by_id_or_404(repo, run, module_id)
    review_repo = _module_review_repo(request)
    suppressions = await review_repo.list_suppressions_for_module(module.id)
    if not any(s.id == suppression_id for s in suppressions):
        raise HTTPException(status_code=404, detail="Suppression not found")
    await review_repo.delete_suppression(suppression_id)
