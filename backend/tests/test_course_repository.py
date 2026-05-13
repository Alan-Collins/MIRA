from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from mira.storage.course_repository import CourseRepository
from mira.storage.sqlite import SqliteRepository, migrate_success_criteria_to_rows


NOW = datetime(2026, 5, 10, 12, 0, tzinfo=timezone.utc)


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


async def test_create_get_list_update_course_template(repo: CourseRepository) -> None:
    template = await repo.create_template(
        template_uid="tmpl-intro-python",
        slug="intro-python",
        title="Intro Python",
        description="Reusable course shell",
    )

    updated = await repo.update_template(template.id, title="Intro Python Updated")

    assert (await repo.get_template(template.id)).title == "Intro Python Updated"
    assert (await repo.get_template_by_slug("intro-python")).id == template.id
    assert [item.slug for item in await repo.list_templates()] == ["intro-python"]
    assert updated.updated_at >= template.created_at


async def test_create_get_list_update_course_run_and_modules(repo: CourseRepository) -> None:
    template = await repo.create_template(
        template_uid="tmpl-cs1",
        slug="cs1",
        title="CS1",
    )
    run = await repo.create_run(
        run_uid="run-cs1-spring-2027",
        template_id=template.id,
        slug="cs1-spring-2027",
        title="CS1 Spring 2027",
        starts_at="2027-01-10T00:00:00+00:00",
        ends_at="2027-05-10T00:00:00+00:00",
    )
    module = await repo.create_module(
        module_uid="mod-week-01",
        course_run_id=run.id,
        slug="week-01",
        title="Week 1",
        position=1,
    )

    updated_run = await repo.update_run(run.id, title="CS1 Spring")
    updated_module = await repo.update_module(module.id, title="Week 1: Values")

    assert (await repo.get_run_by_slug("cs1-spring-2027")).title == "CS1 Spring"
    assert [item.slug for item in await repo.list_runs()] == ["cs1-spring-2027"]
    assert [item.slug for item in await repo.list_modules(run.id)] == ["week-01"]
    assert updated_run.updated_at >= run.created_at
    assert updated_module.title == "Week 1: Values"


async def test_create_get_list_materials_and_assignments(repo: CourseRepository) -> None:
    run = await repo.create_run(
        run_uid="run-python",
        template_id=None,
        slug="python-fall",
        title="Python Fall",
    )
    module = await repo.create_module(
        module_uid="mod-lists",
        course_run_id=run.id,
        slug="lists",
        title="Lists",
    )

    material = await repo.create_material(
        material_uid="mat-lists",
        course_run_id=run.id,
        module_id=module.id,
        slug="lists-notes",
        title="Lists Notes",
        content_type="markdown",
        body="# Lists",
        available_from="2026-05-10T11:00:00+00:00",
    )
    assignment = await repo.create_assignment(
        assignment_uid="asn-lists",
        course_run_id=run.id,
        module_id=module.id,
        slug="lists-hw",
        title="Lists HW",
        prompt_body="Practice lists",
        solution_body="Use append",
        solution_visible_from="2026-05-10T13:00:00+00:00",
    )

    assert (await repo.get_material(material.id)).slug == "lists-notes"
    assert [item.slug for item in await repo.list_materials(run.id)] == ["lists-notes"]
    assert (await repo.get_assignment(assignment.id)).slug == "lists-hw"
    assert [item.slug for item in await repo.list_assignments(run.id)] == ["lists-hw"]


async def test_material_visibility_preview_returns_visible_and_hidden_reasons(repo: CourseRepository) -> None:
    run = await repo.create_run(run_uid="run-vis", template_id=None, slug="vis", title="Vis")
    await repo.create_material(
        material_uid="mat-visible",
        course_run_id=run.id,
        module_id=None,
        slug="visible",
        title="Visible",
        content_type="text",
        body="ready",
        available_from="2026-05-10T11:00:00+00:00",
    )
    await repo.create_material(
        material_uid="mat-hidden",
        course_run_id=run.id,
        module_id=None,
        slug="hidden",
        title="Hidden",
        content_type="text",
        body="later",
        available_from="2026-05-10T13:00:00+00:00",
    )

    preview = await repo.preview_visibility(run.id, now=NOW)

    assert [item.record.slug for item in preview.materials if item.visible] == ["visible"]
    hidden = [item for item in preview.materials if not item.visible]
    assert hidden[0].record.slug == "hidden"
    assert hidden[0].reason == "before_available_from"


async def test_assignment_solution_visibility_strips_locked_solution(repo: CourseRepository) -> None:
    run = await repo.create_run(run_uid="run-sol", template_id=None, slug="sol", title="Sol")
    assignment = await repo.create_assignment(
        assignment_uid="asn-sol",
        course_run_id=run.id,
        module_id=None,
        slug="sol-hw",
        title="Sol HW",
        prompt_body="Solve it",
        solution_body="Secret answer",
        solution_visible_from="2026-05-10T13:00:00+00:00",
    )

    locked = await repo.get_assignment_for_student(assignment.id, now=NOW)
    unlocked = await repo.get_assignment_for_student(
        assignment.id,
        now=datetime(2026, 5, 10, 14, 0, tzinfo=timezone.utc),
    )

    assert locked.solution_body is None
    assert unlocked.solution_body == "Secret answer"


# ---------------------------------------------------------------------------
# Legacy success_criteria migration tests
# ---------------------------------------------------------------------------

async def test_legacy_success_criteria_text_migrates_to_criterion_rows(
    sqlite_repo: SqliteRepository,
    repo: CourseRepository,
) -> None:
    run = await repo.create_run(run_uid="run-mig", template_id=None, slug="mig", title="Mig")
    obj = await repo.create_objective(
        objective_uid="obj-mig",
        course_run_id=run.id,
        module_id=None,
        slug="obj-mig",
        label="Obj with legacy criteria",
        success_criteria="- foo\n- bar\n* baz",
    )

    await migrate_success_criteria_to_rows(sqlite_repo._conn)

    criteria = await repo.list_criteria_for_objective(obj.id)
    assert len(criteria) == 3
    assert [c.label for c in criteria] == ["foo", "bar", "baz"]
    assert [c.position for c in criteria] == [0, 1, 2]


async def test_legacy_migration_is_idempotent(
    sqlite_repo: SqliteRepository,
    repo: CourseRepository,
) -> None:
    run = await repo.create_run(run_uid="run-idem", template_id=None, slug="idem", title="Idem")
    obj = await repo.create_objective(
        objective_uid="obj-idem",
        course_run_id=run.id,
        module_id=None,
        slug="obj-idem",
        label="Idempotent",
        success_criteria="- alpha\n- beta",
    )

    await migrate_success_criteria_to_rows(sqlite_repo._conn)
    await migrate_success_criteria_to_rows(sqlite_repo._conn)

    criteria = await repo.list_criteria_for_objective(obj.id)
    assert len(criteria) == 2


async def test_legacy_migration_skips_objectives_with_existing_criteria(
    sqlite_repo: SqliteRepository,
    repo: CourseRepository,
) -> None:
    run = await repo.create_run(run_uid="run-skip", template_id=None, slug="skip", title="Skip")
    obj = await repo.create_objective(
        objective_uid="obj-skip",
        course_run_id=run.id,
        module_id=None,
        slug="obj-skip",
        label="Pre-seeded",
        success_criteria="- from_text",
    )
    # Pre-seed a criterion row
    pre = await repo.create_criterion(obj.id, position=0, label="pre_existing")

    await migrate_success_criteria_to_rows(sqlite_repo._conn)

    criteria = await repo.list_criteria_for_objective(obj.id)
    # Should still be exactly 1 row — the pre-seeded one, not duplicated or replaced
    assert len(criteria) == 1
    assert criteria[0].id == pre.id


async def test_objective_candidate_persists_criteria_as_objects(
    repo: CourseRepository,
) -> None:
    run = await repo.create_run(run_uid="run-c", template_id=None, slug="cand-run", title="Cand")
    module = await repo.create_module(
        module_uid="mod-c", course_run_id=run.id, slug="m1", title="M1"
    )
    criteria = [
        {"label": "First criterion", "description": "explained"},
        {"label": "Second criterion", "description": None},
    ]
    candidate = await repo.create_objective_candidate(
        candidate_uid="cand-1",
        course_run_id=run.id,
        module_id=module.id,
        slug="obj",
        label="An objective",
        criteria=criteria,
    )

    assert candidate.criteria == criteria
    listed = await repo.list_objective_candidates(course_run_id=run.id)
    assert listed[0].criteria == criteria
