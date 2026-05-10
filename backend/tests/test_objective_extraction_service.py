from __future__ import annotations

import json
from pathlib import Path

import pytest

from mira.course.objective_extraction_service import (
    OBJECTIVE_EXTRACTION_OUTPUT_CONFIG,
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


def _valid_response() -> str:
    return json.dumps(
        {
            "objectives": [
                {
                    "slug": "tuple-mutability",
                    "label": "Tuple mutability",
                    "description": "Explain that tuples cannot be modified by item assignment.",
                    "success_criteria": [
                        "Student distinguishes modifying a list from modifying a tuple.",
                        "Student predicts tuple item assignment raises TypeError.",
                    ],
                    "source_material_slugs": ["week-03-data-structures-notes"],
                    "rationale": "The material contrasts mutable and immutable sequence types.",
                }
            ]
        }
    )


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
    assert candidates[0].success_criteria == [
        "Student distinguishes modifying a list from modifying a tuple.",
        "Student predicts tuple item assignment raises TypeError.",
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
    assert logs[0].raw_output == _valid_response()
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
