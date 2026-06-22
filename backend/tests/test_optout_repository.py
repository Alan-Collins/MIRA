"""StudentObjectiveOptoutRepository + the student_optout_enabled config helper."""

from __future__ import annotations

from pathlib import Path

import pytest

from mira.storage.config_repository import ConfigRepository
from mira.storage.course_repository import CourseRepository
from mira.storage.optout_repository import (
    OPTOUT_ENABLED_CONFIG_KEY,
    StudentObjectiveOptoutRepository,
    student_optout_enabled,
)
from mira.storage.sqlite import SqliteRepository

from .conftest import seed_users


@pytest.fixture
async def repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "student-1"))
    try:
        yield repo
    finally:
        await repo.close()


async def _objective_ids(repo: SqliteRepository, count: int) -> list[int]:
    course_repo = CourseRepository(repo._conn)
    run = await course_repo.create_run(
        run_uid="run-o", template_id=None, slug="o-run", title="O"
    )
    ids = []
    for i in range(count):
        obj = await course_repo.create_objective(
            objective_uid=f"obj-{i}", course_run_id=run.id, module_id=None,
            slug=f"obj-{i}", label=f"Obj {i}",
        )
        ids.append(obj.id)
    return ids


async def test_set_clear_and_list_optouts(repo: SqliteRepository) -> None:
    a, b = await _objective_ids(repo, 2)
    opt = StudentObjectiveOptoutRepository(repo._conn)
    assert await opt.list_optouts("1") == set()

    await opt.set_optout("1", a)
    await opt.set_optout("1", a)  # idempotent
    await opt.set_optout("1", b)
    assert await opt.list_optouts("1") == {a, b}

    await opt.clear_optout("1", a)
    assert await opt.list_optouts("1") == {b}


async def test_bulk_set_and_clear_optouts(repo: SqliteRepository) -> None:
    a, b, c = await _objective_ids(repo, 3)
    opt = StudentObjectiveOptoutRepository(repo._conn)
    await opt.set_optouts("1", [a, b, c], opted_out=True)
    assert await opt.list_optouts("1") == {a, b, c}
    await opt.set_optouts("1", [a, b], opted_out=False)
    assert await opt.list_optouts("1") == {c}


async def test_optout_enabled_defaults_false_and_reads_config(repo: SqliteRepository) -> None:
    config = ConfigRepository(repo._conn)
    assert await student_optout_enabled(config) is False
    await config.set(OPTOUT_ENABLED_CONFIG_KEY, "true")
    assert await student_optout_enabled(config) is True
    await config.set(OPTOUT_ENABLED_CONFIG_KEY, "false")
    assert await student_optout_enabled(config) is False
