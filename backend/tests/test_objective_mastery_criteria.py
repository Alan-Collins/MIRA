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


async def _make_objective(repo: CourseRepository, run_id: int, *, slug: str = "obj-1") -> int:
    obj = await repo.create_objective(
        objective_uid=f"uid-{slug}",
        course_run_id=run_id,
        module_id=None,
        slug=slug,
        label="Test Objective",
    )
    return obj.id


async def _make_run(repo: CourseRepository) -> int:
    run = await repo.create_run(
        run_uid="run-uid-1",
        template_id=None,
        slug="cs1-spring",
        title="CS1 Spring",
    )
    return run.id


async def test_create_criterion_assigns_uid_and_position(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)

    c0 = await repo.create_criterion(obj_id, position=0, label="Can write loops")
    c1 = await repo.create_criterion(obj_id, position=1, label="Can use recursion")

    assert c0.criterion_uid and c1.criterion_uid
    assert c0.criterion_uid != c1.criterion_uid
    assert c0.position == 0
    assert c1.position == 1
    assert c0.objective_id == obj_id
    assert c1.objective_id == obj_id


async def test_list_criteria_for_objective_returns_ordered(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)

    await repo.create_criterion(obj_id, position=2, label="Third")
    await repo.create_criterion(obj_id, position=0, label="First")
    await repo.create_criterion(obj_id, position=1, label="Second")

    criteria = await repo.list_criteria_for_objective(obj_id)
    assert [c.label for c in criteria] == ["First", "Second", "Third"]


async def test_update_criterion_changes_label_and_description(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)
    c = await repo.create_criterion(obj_id, position=0, label="Original label")

    updated = await repo.update_criterion(c.id, label="New label", description="A detail")

    assert updated.label == "New label"
    assert updated.description == "A detail"
    assert updated.position == 0  # unchanged


async def test_update_criterion_partial_update_only_changes_given_fields(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)
    c = await repo.create_criterion(obj_id, position=0, label="Original", description="Desc")

    updated = await repo.update_criterion(c.id, label="Changed")

    assert updated.label == "Changed"
    assert updated.description == "Desc"  # untouched


async def test_reorder_criteria_atomic(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)

    c0 = await repo.create_criterion(obj_id, position=0, label="A")
    c1 = await repo.create_criterion(obj_id, position=1, label="B")
    c2 = await repo.create_criterion(obj_id, position=2, label="C")

    # Reverse the order
    reordered = await repo.reorder_criteria(obj_id, [c2.id, c1.id, c0.id])

    assert reordered[0].id == c2.id and reordered[0].position == 0
    assert reordered[1].id == c1.id and reordered[1].position == 1
    assert reordered[2].id == c0.id and reordered[2].position == 2


async def test_reorder_criteria_rejects_foreign_criterion(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id1 = await _make_objective(repo, run_id, slug="obj-1")
    obj_id2 = await _make_objective(repo, run_id, slug="obj-2")

    c_mine = await repo.create_criterion(obj_id1, position=0, label="Mine")
    c_foreign = await repo.create_criterion(obj_id2, position=0, label="Foreign")

    with pytest.raises((ValueError, KeyError)):
        await repo.reorder_criteria(obj_id1, [c_mine.id, c_foreign.id])


async def test_delete_criterion_cascades_summary_criterion_to_null(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)
    mat = await repo.create_material(
        material_uid="mat-1",
        course_run_id=run_id,
        module_id=None,
        slug="notes-1",
        title="Notes",
        content_type="markdown",
        body="# Hi",
    )
    c = await repo.create_criterion(obj_id, position=0, label="Crit")
    summary = await repo.create_summary(
        objective_id=obj_id,
        criterion_id=c.id,
        summary_body="Good coverage",
        source_material_id=mat.id,
        support_status="supported",
    )

    await repo.delete_criterion(c.id)

    # Criterion row is gone
    assert await repo.get_criterion(c.id) is None
    # Summary still exists but criterion_id is NULL
    fetched = await repo.get_summary(summary.id)
    assert fetched is not None
    assert fetched.criterion_id is None


async def test_visible_to_persona_default_true_and_settable_false(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)

    c_default = await repo.create_criterion(obj_id, position=0, label="Default visibility")
    c_hidden = await repo.create_criterion(obj_id, position=1, label="Hidden from persona", visible_to_persona=False)

    assert c_default.visible_to_persona is True
    assert c_hidden.visible_to_persona is False

    # Can flip it back
    updated = await repo.update_criterion(c_hidden.id, visible_to_persona=True)
    assert updated.visible_to_persona is True


async def test_get_criterion_by_uid(repo: CourseRepository) -> None:
    run_id = await _make_run(repo)
    obj_id = await _make_objective(repo, run_id)
    c = await repo.create_criterion(obj_id, position=0, label="UID lookup")

    found = await repo.get_criterion_by_uid(c.criterion_uid)
    assert found is not None
    assert found.id == c.id

    assert await repo.get_criterion_by_uid("nonexistent-uid") is None
