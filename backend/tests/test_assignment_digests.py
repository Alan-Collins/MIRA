from __future__ import annotations

from pathlib import Path

import pytest

from mira.storage.course_repository import CourseRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


async def _assignment(repo: CourseRepository):
    run = await repo.create_run(run_uid="r", template_id=None, slug="cs1", title="CS1")
    assignment = await repo.create_assignment(
        assignment_uid="a",
        course_run_id=run.id,
        module_id=None,
        slug="hw1",
        title="HW1",
        prompt_body="Implement isPCR.",
        solution_body="Use BLASTN.",
        status="available",
        release_at=None,
        due_at=None,
        solution_visible_from=None,
        pre_due_help_policy="",
        post_due_help_policy="",
        archived_at=None,
    )
    return run, assignment


async def test_create_digest_persists_fields(repo: CourseRepository) -> None:
    _run, assignment = await _assignment(repo)
    digest = await repo.create_assignment_digest(
        assignment_id=assignment.id,
        target="prompt",
        overview="Implement in-silico PCR with BLASTN.",
        assessed_objective_slugs=["sequence-alignment"],
        sections=[
            {"heading": "Background", "treatment": "summarize", "content": "Topics: PCR, primers."},
            {"heading": "Task", "treatment": "verbatim", "content": "Implement isPCR."},
        ],
        status="draft",
        audit_log_id=None,
    )
    assert digest.digest_uid
    assert digest.assignment_id == assignment.id
    assert digest.target == "prompt"
    assert digest.overview.startswith("Implement in-silico")
    assert digest.assessed_objective_slugs == ["sequence-alignment"]
    assert digest.sections[1]["treatment"] == "verbatim"
    assert digest.status == "draft"


async def test_create_digest_replaces_existing_for_same_target(repo: CourseRepository) -> None:
    _run, assignment = await _assignment(repo)
    await repo.create_assignment_digest(
        assignment_id=assignment.id, target="prompt", overview="v1",
        assessed_objective_slugs=[], sections=[],
    )
    await repo.create_assignment_digest(
        assignment_id=assignment.id, target="prompt", overview="v2",
        assessed_objective_slugs=[], sections=[],
    )
    digests = await repo.list_assignment_digests(assignment.id)
    prompts = [d for d in digests if d.target == "prompt"]
    assert len(prompts) == 1
    assert prompts[0].overview == "v2"


async def test_prompt_and_solution_digests_coexist(repo: CourseRepository) -> None:
    _run, assignment = await _assignment(repo)
    await repo.create_assignment_digest(
        assignment_id=assignment.id, target="prompt", overview="p",
        assessed_objective_slugs=[], sections=[],
    )
    await repo.create_assignment_digest(
        assignment_id=assignment.id, target="solution", overview="s",
        assessed_objective_slugs=[], sections=[],
    )
    digests = await repo.list_assignment_digests(assignment.id)
    assert {d.target for d in digests} == {"prompt", "solution"}
    assert (await repo.get_assignment_digest(assignment.id, "solution")).overview == "s"


async def test_update_digest_status_and_sections(repo: CourseRepository) -> None:
    _run, assignment = await _assignment(repo)
    d = await repo.create_assignment_digest(
        assignment_id=assignment.id, target="prompt", overview="o",
        assessed_objective_slugs=[], sections=[{"heading": "x", "treatment": "verbatim", "content": "y"}],
    )
    updated = await repo.update_assignment_digest(d.id, status="approved")
    assert updated.status == "approved"
    assert updated.sections[0]["content"] == "y"
    revised = await repo.update_assignment_digest(
        d.id, sections=[{"heading": "x", "treatment": "summarize", "content": "z"}]
    )
    assert revised.sections[0]["treatment"] == "summarize"
    assert revised.status == "approved"


async def test_deleting_assignment_cascades_to_digests(repo: CourseRepository) -> None:
    _run, assignment = await _assignment(repo)
    await repo.create_assignment_digest(
        assignment_id=assignment.id, target="prompt", overview="o",
        assessed_objective_slugs=[], sections=[],
    )
    await repo.delete_assignment(assignment.id)
    assert await repo.list_assignment_digests(assignment.id) == []
