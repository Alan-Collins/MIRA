from __future__ import annotations

import pytest
from pathlib import Path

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


async def _make_run(repo: CourseRepository, *, slug: str = "cs1-spring") -> int:
    run = await repo.create_run(
        run_uid=f"run-uid-{slug}",
        template_id=None,
        slug=slug,
        title="CS1 Spring",
    )
    return run.id


async def _make_objective(repo: CourseRepository, run_id: int, *, slug: str = "obj-1") -> int:
    obj = await repo.create_objective(
        objective_uid=f"uid-{slug}-{run_id}",
        course_run_id=run_id,
        module_id=None,
        slug=slug,
        label="Test Objective",
    )
    return obj.id


async def _make_material(repo: CourseRepository, run_id: int, *, slug: str = "notes-1") -> int:
    mat = await repo.create_material(
        material_uid=f"mat-{slug}",
        course_run_id=run_id,
        module_id=None,
        slug=slug,
        title="Notes",
        content_type="markdown",
        body="# Hi",
    )
    return mat.id


async def test_create_summary_persists_all_fields(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)
    mat_id = await _make_material(repo, run_id)
    crit = await repo.create_criterion(obj_id, position=0, label="Crit")

    summary = await repo.create_summary(
        objective_id=obj_id,
        criterion_id=crit.id,
        summary_body="Covers loops well",
        source_material_id=mat_id,
        source_anchor="section-3",
        support_status="supported",
        status="approved",
        audit_log_id=None,
    )

    assert summary.summary_uid
    assert summary.objective_id == obj_id
    assert summary.criterion_id == crit.id
    assert summary.summary_body == "Covers loops well"
    assert summary.source_material_id == mat_id
    assert summary.source_anchor == "section-3"
    assert summary.support_status == "supported"
    assert summary.status == "approved"
    assert summary.audit_log_id is None


async def test_status_defaults_to_draft(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)
    mat_id = await _make_material(repo, run_id)

    summary = await repo.create_summary(
        objective_id=obj_id,
        criterion_id=None,
        summary_body="Draft coverage",
        source_material_id=mat_id,
        support_status="weak",
    )

    assert summary.status == "draft"


async def test_check_constraints_reject_invalid_support_status_and_status(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)
    mat_id = await _make_material(repo, run_id)

    with pytest.raises(Exception):  # aiosqlite.IntegrityError or similar
        await repo.create_summary(
            objective_id=obj_id,
            criterion_id=None,
            summary_body="Bad",
            source_material_id=mat_id,
            support_status="excellent",  # invalid
        )

    with pytest.raises(Exception):
        await repo.create_summary(
            objective_id=obj_id,
            criterion_id=None,
            summary_body="Bad",
            source_material_id=mat_id,
            support_status="supported",
            status="in_review",  # invalid
        )


async def test_list_summaries_for_objective_includes_criterion_specific_and_overall(
    repo: CourseRepository,
) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)
    mat_id = await _make_material(repo, run_id)
    crit = await repo.create_criterion(obj_id, position=0, label="Crit")

    overall = await repo.create_summary(
        objective_id=obj_id,
        criterion_id=None,
        summary_body="Overall coverage",
        source_material_id=mat_id,
        support_status="weak",
    )
    specific = await repo.create_summary(
        objective_id=obj_id,
        criterion_id=crit.id,
        summary_body="Criterion coverage",
        source_material_id=mat_id,
        support_status="supported",
    )

    summaries = await repo.list_summaries_for_objective(obj_id)
    ids = {s.id for s in summaries}
    assert overall.id in ids
    assert specific.id in ids


async def test_list_summaries_for_criterion_only_returns_criterion_rows(
    repo: CourseRepository,
) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)
    mat_id = await _make_material(repo, run_id)
    crit = await repo.create_criterion(obj_id, position=0, label="Crit")

    await repo.create_summary(
        objective_id=obj_id,
        criterion_id=None,
        summary_body="Overall – should not appear",
        source_material_id=mat_id,
        support_status="unsupported",
    )
    specific = await repo.create_summary(
        objective_id=obj_id,
        criterion_id=crit.id,
        summary_body="Specific",
        source_material_id=mat_id,
        support_status="supported",
    )

    results = await repo.list_summaries_for_criterion(crit.id)
    assert len(results) == 1
    assert results[0].id == specific.id


async def test_list_flagged_summaries_scopes_by_course_run(repo: CourseRepository) -> None:
    run_id1 = await _make_run(repo, slug="run-1")
    run_id2 = await _make_run(repo, slug="run-2")
    obj_id1 = await _make_objective(repo, run_id1, slug="obj-r1")
    obj_id2 = await _make_objective(repo, run_id2, slug="obj-r2")
    mat_id1 = await _make_material(repo, run_id1, slug="mat-r1")
    mat_id2 = await _make_material(repo, run_id2, slug="mat-r2")

    s1 = await repo.create_summary(
        objective_id=obj_id1,
        criterion_id=None,
        summary_body="Flagged in run 1",
        source_material_id=mat_id1,
        support_status="weak",
        status="flagged",
    )
    s2 = await repo.create_summary(
        objective_id=obj_id2,
        criterion_id=None,
        summary_body="Flagged in run 2",
        source_material_id=mat_id2,
        support_status="unsupported",
        status="flagged",
    )

    flagged1 = await repo.list_flagged_summaries(run_id1)
    flagged2 = await repo.list_flagged_summaries(run_id2)

    assert {s.id for s in flagged1} == {s1.id}
    assert {s.id for s in flagged2} == {s2.id}


async def test_update_summary_partial_update(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)
    mat_id = await _make_material(repo, run_id)

    s = await repo.create_summary(
        objective_id=obj_id,
        criterion_id=None,
        summary_body="Original body",
        source_material_id=mat_id,
        support_status="weak",
        status="draft",
    )

    updated = await repo.update_summary(s.id, summary_body="Revised body")
    assert updated.summary_body == "Revised body"
    assert updated.status == "draft"  # unchanged

    approved = await repo.update_summary(s.id, status="approved")
    assert approved.status == "approved"
    assert approved.summary_body == "Revised body"  # unchanged from last update


async def test_delete_summary(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)
    mat_id = await _make_material(repo, run_id)

    s = await repo.create_summary(
        objective_id=obj_id,
        criterion_id=None,
        summary_body="To be deleted",
        source_material_id=mat_id,
        support_status="supported",
    )

    await repo.delete_summary(s.id)
    assert await repo.get_summary(s.id) is None
