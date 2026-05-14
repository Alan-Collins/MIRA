from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from mira.course.objective_extraction_service import (
    OBJECTIVE_EXTRACTION_OUTPUT_CONFIG,
    ExtractedObjectives,
    ObjectiveExtractionService,
)
from mira.personas.prompt_loader import PromptLoader
from mira.storage.course_repository import CourseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.sqlite import SqliteRepository


PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def course_repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


@pytest.fixture
def audit_repo(sqlite_repo: SqliteRepository) -> PipelineAuditRepository:
    return PipelineAuditRepository(sqlite_repo._conn)


class FakeLLM:
    def __init__(self, response: str | BaseException) -> None:
        self.response = response
        self.calls: list[dict] = []

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        self.calls.append({"system": system, "messages": messages, "kwargs": kwargs})
        if isinstance(self.response, BaseException):
            raise self.response
        return self.response


async def _seed_module(repo: CourseRepository):
    run = await repo.create_run(
        run_uid="run-cs1",
        template_id=None,
        slug="cs1-spring",
        title="CS1 Spring",
    )
    module = await repo.create_module(
        module_uid="mod-week-03",
        course_run_id=run.id,
        slug="week-03",
        title="Week 3",
    )
    material = await repo.create_material(
        material_uid="mat-tuples",
        course_run_id=run.id,
        module_id=module.id,
        slug="week-03-data-structures-notes",
        title="Data Structures Notes",
        content_type="markdown",
        body="Tuples cannot be modified by item assignment.",
    )
    return run, module, material


def _objective_json(slug: str = "tuple-mutability", criteria_count: int = 2) -> dict:
    return {
        "slug": slug,
        "label": "Tuple mutability",
        "description": "Explain that tuples cannot be modified by item assignment.",
        "criteria": [
            {
                "label": f"Criterion {i + 1}",
                "description": f"Behaviorally checkable criterion {i + 1}",
            }
            for i in range(criteria_count)
        ],
        "source_material_slugs": ["week-03-data-structures-notes"],
        "rationale": "The material contrasts mutable and immutable sequence types.",
    }


def _valid_response(reconciliation: list | None = None) -> str:
    payload = {"objectives": [_objective_json()]}
    if reconciliation is not None:
        payload["reconciliation"] = reconciliation
    return json.dumps(payload)


async def test_extraction_passes_output_config_writes_audit_and_candidates(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    await _seed_module(course_repo)
    llm = FakeLLM(_valid_response())
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    candidates = await service.extract_for_module(
        course_run_slug="cs1-spring",
        module_slug="week-03",
    )

    assert llm.calls[0]["kwargs"]["output_config"] is OBJECTIVE_EXTRACTION_OUTPUT_CONFIG
    assert llm.calls[0]["kwargs"].get("cache", False) is False
    assert "internal curriculum analysis" in llm.calls[0]["system"]
    assert candidates[0].slug == "tuple-mutability"
    assert candidates[0].criteria == [
        {"label": "Criterion 1", "description": "Behaviorally checkable criterion 1"},
        {"label": "Criterion 2", "description": "Behaviorally checkable criterion 2"},
    ]
    assert candidates[0].source_material_slugs == ["week-03-data-structures-notes"]

    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert len(logs) == 1
    assert logs[0].status == "succeeded"
    assert logs[0].model == "claude-test"
    assert logs[0].label == "course_objective_extraction"
    assert logs[0].rendered_prompt
    assert logs[0].input_json["module"]["slug"] == "week-03"
    assert logs[0].output_config_json == OBJECTIVE_EXTRACTION_OUTPUT_CONFIG
    assert logs[0].parsed_output_json["objectives"][0]["slug"] == "tuple-mutability"
    assert logs[0].validation_error is None
    assert candidates[0].audit_log_id == logs[0].id


async def test_invalid_output_writes_failed_audit(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    await _seed_module(course_repo)
    llm = FakeLLM(json.dumps({"objectives": [{"slug": "", "label": ""}]}))
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    with pytest.raises(ValueError):
        await service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")

    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert len(logs) == 1
    assert logs[0].status == "failed"
    assert logs[0].raw_output is not None
    assert "validation" in logs[0].validation_error.lower()
    assert await course_repo.list_objective_candidates(course_run_id=1) == []


async def test_extraction_uses_config_repo_model_override(
    sqlite_repo: SqliteRepository,
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """When objective_extraction_model is set in config_repo, the LLM call uses it."""
    from mira.storage.config_repository import ConfigRepository

    config_repo = ConfigRepository(sqlite_repo._conn)
    await config_repo.set("objective_extraction_model", "claude-opus-4-7")
    await _seed_module(course_repo)
    llm = FakeLLM(_valid_response())
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="constructor-fallback",
        config_repo=config_repo,
    )

    await service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")

    assert llm.calls[0]["kwargs"]["model"] == "claude-opus-4-7"
    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert logs[0].model == "claude-opus-4-7"


async def test_extraction_falls_back_to_constructor_model_without_config(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """When no config_repo is supplied, the LLM call uses the constructor model."""
    await _seed_module(course_repo)
    llm = FakeLLM(_valid_response())
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="constructor-fallback",
    )

    await service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")

    assert llm.calls[0]["kwargs"]["model"] == "constructor-fallback"


async def test_llm_exception_writes_failed_audit(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    await _seed_module(course_repo)
    llm = FakeLLM(RuntimeError("llm unavailable"))
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    with pytest.raises(RuntimeError):
        await service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")

    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert logs[0].status == "failed"
    assert logs[0].validation_error == "llm unavailable"


def test_output_config_accepts_criteria_with_objects() -> None:
    payload = {
        "objectives": [_objective_json(criteria_count=3)],
        "reconciliation": [],
    }
    parsed = ExtractedObjectives.model_validate(payload)
    assert len(parsed.objectives[0].criteria) == 3
    assert parsed.objectives[0].criteria[0].label == "Criterion 1"


def test_invalid_criterion_count_rejected() -> None:
    too_few = {"objectives": [_objective_json(criteria_count=1)]}
    too_many = {"objectives": [_objective_json(criteria_count=6)]}
    with pytest.raises(ValidationError):
        ExtractedObjectives.model_validate(too_few)
    with pytest.raises(ValidationError):
        ExtractedObjectives.model_validate(too_many)
    # 2-5 are valid
    for n in (2, 3, 4, 5):
        ExtractedObjectives.model_validate({"objectives": [_objective_json(criteria_count=n)]})


async def test_reconciliation_field_persisted_on_audit(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    await _seed_module(course_repo)
    findings = [
        {
            "kind": "added_by_llm",
            "instructor_label": None,
            "unified_slug": "tuple-mutability",
            "note": "Material teaches this but instructor list omitted it.",
        },
        {
            "kind": "instructor_objective_unsupported",
            "instructor_label": "List comprehensions",
            "unified_slug": None,
            "note": "Mentioned in heading only.",
        },
    ]
    llm = FakeLLM(_valid_response(reconciliation=findings))
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    await service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")

    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert logs[0].parsed_output_json["reconciliation"] == findings


async def test_candidate_persists_criteria_as_objects(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    await _seed_module(course_repo)
    llm = FakeLLM(_valid_response())
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    candidates = await service.extract_for_module(
        course_run_slug="cs1-spring",
        module_slug="week-03",
    )

    # Re-read so we see what's actually persisted, not just what was returned.
    listed = await course_repo.list_objective_candidates(course_run_id=candidates[0].course_run_id)
    assert listed[0].criteria == [
        {"label": "Criterion 1", "description": "Behaviorally checkable criterion 1"},
        {"label": "Criterion 2", "description": "Behaviorally checkable criterion 2"},
    ]
