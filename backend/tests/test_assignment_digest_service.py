from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from mira.course.assignment_digest_service import (
    ASSIGNMENT_DIGEST_OUTPUT_CONFIG,
    AssignmentDigestAlreadyRunning,
    AssignmentDigestService,
)
from mira.personas.prompt_loader import PromptLoader
from mira.storage.course_repository import CourseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.sqlite import SqliteRepository

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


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
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    async def complete(self, *, system, messages, **kwargs) -> str:
        self.calls.append({"system": system, "messages": messages, "kwargs": kwargs})
        return self.responses.pop(0)


async def _seed(course_repo: CourseRepository, *, solution: str | None = "Use BLASTN to align."):
    run = await course_repo.create_run(run_uid="r", template_id=None, slug="bio1", title="Bio 1")
    await course_repo.create_objective(
        objective_uid="o1", course_run_id=run.id, module_id=None,
        slug="sequence-alignment", label="Sequence alignment", status="approved",
    )
    assignment = await course_repo.create_assignment(
        assignment_uid="a", course_run_id=run.id, module_id=None,
        slug="ispcr", title="In-silico PCR",
        prompt_body="# Background\nPCR amplifies DNA.\n# Task\nImplement isPCR with BLASTN.",
        solution_body=solution,
        status="available", release_at=None, due_at=None, solution_visible_from=None,
        pre_due_help_policy="", post_due_help_policy="", archived_at=None,
    )
    return run, assignment


def _digest_payload(*, slugs=None, overview="Implement isPCR.") -> str:
    return json.dumps({
        "overview": overview,
        "assessed_objective_slugs": slugs if slugs is not None else ["sequence-alignment"],
        "sections": [
            {"heading": "Background", "treatment": "summarize", "content": "PCR background."},
            {"heading": "Task", "treatment": "verbatim", "content": "Implement isPCR with BLASTN."},
        ],
    })


def _service(course_repo, audit_repo, llm) -> AssignmentDigestService:
    return AssignmentDigestService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )


async def test_index_assignment_persists_prompt_and_solution_digests(
    course_repo: CourseRepository, audit_repo: PipelineAuditRepository
) -> None:
    _run, assignment = await _seed(course_repo)
    llm = FakeLLM([_digest_payload(), _digest_payload(overview="Solution.")])
    service = _service(course_repo, audit_repo, llm)

    created = await service.index_assignment(course_run_slug="bio1", assignment_slug="ispcr")

    assert {d.target for d in created} == {"prompt", "solution"}
    prompt = await course_repo.get_assignment_digest(assignment.id, "prompt")
    assert prompt.overview == "Implement isPCR."
    assert prompt.assessed_objective_slugs == ["sequence-alignment"]
    assert prompt.sections[1]["treatment"] == "verbatim"
    # No caching for pipeline workers.
    assert all(c["kwargs"].get("cache", False) is False for c in llm.calls)
    assert all(c["kwargs"]["output_config"] is ASSIGNMENT_DIGEST_OUTPUT_CONFIG for c in llm.calls)


async def test_index_assignment_skips_solution_when_absent(
    course_repo: CourseRepository, audit_repo: PipelineAuditRepository
) -> None:
    _run, assignment = await _seed(course_repo, solution=None)
    llm = FakeLLM([_digest_payload()])
    service = _service(course_repo, audit_repo, llm)

    created = await service.index_assignment(course_run_slug="bio1", assignment_slug="ispcr")

    assert {d.target for d in created} == {"prompt"}
    assert len(llm.calls) == 1


async def test_index_assignment_drops_unknown_objective_slugs(
    course_repo: CourseRepository, audit_repo: PipelineAuditRepository
) -> None:
    _run, assignment = await _seed(course_repo, solution=None)
    llm = FakeLLM([_digest_payload(slugs=["sequence-alignment", "hallucinated-slug"])])
    service = _service(course_repo, audit_repo, llm)

    await service.index_assignment(course_run_slug="bio1", assignment_slug="ispcr")

    prompt = await course_repo.get_assignment_digest(assignment.id, "prompt")
    assert prompt.assessed_objective_slugs == ["sequence-alignment"]


async def test_reindex_replaces_existing_digest(
    course_repo: CourseRepository, audit_repo: PipelineAuditRepository
) -> None:
    _run, assignment = await _seed(course_repo, solution=None)
    service = _service(course_repo, audit_repo, FakeLLM([_digest_payload(overview="v1")]))
    await service.index_assignment(course_run_slug="bio1", assignment_slug="ispcr")
    service2 = _service(course_repo, audit_repo, FakeLLM([_digest_payload(overview="v2")]))
    await service2.index_assignment(course_run_slug="bio1", assignment_slug="ispcr")

    digests = await course_repo.list_assignment_digests(assignment.id)
    prompts = [d for d in digests if d.target == "prompt"]
    assert len(prompts) == 1
    assert prompts[0].overview == "v2"


async def test_audit_log_written_per_target(
    course_repo: CourseRepository, audit_repo: PipelineAuditRepository
) -> None:
    _run, assignment = await _seed(course_repo)
    service = _service(course_repo, audit_repo, FakeLLM([_digest_payload(), _digest_payload()]))
    created = await service.index_assignment(course_run_slug="bio1", assignment_slug="ispcr")
    assert all(d.audit_log_id is not None for d in created)


async def test_index_records_source_so_later_edits_mark_digest_stale(
    course_repo: CourseRepository, audit_repo: PipelineAuditRepository
) -> None:
    from mira.course.assignment_digest_service import digest_is_stale

    _run, assignment = await _seed(course_repo, solution=None)
    service = _service(course_repo, audit_repo, FakeLLM([_digest_payload()]))
    await service.index_assignment(course_run_slug="bio1", assignment_slug="ispcr")

    digest = await course_repo.get_assignment_digest(assignment.id, "prompt")
    assert digest_is_stale(digest, assignment) is False

    edited = await course_repo.update_assignment(assignment.id, prompt_body="# Task\nNew task.")
    assert digest_is_stale(digest, edited) is True


async def test_reindex_after_solution_removed_drops_old_solution_digest(
    course_repo: CourseRepository, audit_repo: PipelineAuditRepository
) -> None:
    _run, assignment = await _seed(course_repo)
    service = _service(
        course_repo, audit_repo, FakeLLM([_digest_payload(), _digest_payload(overview="Sol.")])
    )
    await service.index_assignment(course_run_slug="bio1", assignment_slug="ispcr")
    await course_repo.update_assignment(assignment.id, solution_body="")

    service2 = _service(course_repo, audit_repo, FakeLLM([_digest_payload()]))
    await service2.index_assignment(course_run_slug="bio1", assignment_slug="ispcr")

    assert await course_repo.get_assignment_digest(assignment.id, "solution") is None
