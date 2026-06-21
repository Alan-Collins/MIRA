"""ExerciseFileRepository: metadata CRUD, aggregate sizing, cascade delete."""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import seed_users
from mira.storage.sqlite import SqliteRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.exercise_file_repository import ExerciseFileRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, 1), (2, 2))
    try:
        yield r
    finally:
        await r.close()


@pytest.fixture
async def exercises(sqlite_repo: SqliteRepository):
    return ExerciseRepository(sqlite_repo._conn)


@pytest.fixture
async def files(sqlite_repo: SqliteRepository):
    return ExerciseFileRepository(sqlite_repo._conn)


async def _make_exercise(exercises: ExerciseRepository) -> int:
    ex = await exercises.create(kind="pair_coding", title="Data ex")
    return ex.id


async def test_create_and_list(exercises, files):
    ex_id = await _make_exercise(exercises)
    rec = await files.create(
        exercise_id=ex_id, filename="data.csv", content_sha256="abc", size_bytes=10
    )
    assert rec.id is not None
    assert rec.filename == "data.csv"
    assert rec.size_bytes == 10

    listed = await files.list_for_exercise(ex_id)
    assert [f.filename for f in listed] == ["data.csv"]


async def test_total_bytes_for_exercise(exercises, files):
    ex_id = await _make_exercise(exercises)
    await files.create(exercise_id=ex_id, filename="a.csv", content_sha256="x", size_bytes=10)
    await files.create(exercise_id=ex_id, filename="b.csv", content_sha256="y", size_bytes=25)
    assert await files.total_bytes_for_exercise(ex_id) == 35


async def test_total_bytes_empty_is_zero(exercises, files):
    ex_id = await _make_exercise(exercises)
    assert await files.total_bytes_for_exercise(ex_id) == 0


async def test_create_upserts_on_same_filename(exercises, files):
    ex_id = await _make_exercise(exercises)
    await files.create(exercise_id=ex_id, filename="a.csv", content_sha256="x", size_bytes=10)
    await files.create(exercise_id=ex_id, filename="a.csv", content_sha256="z", size_bytes=99)
    listed = await files.list_for_exercise(ex_id)
    assert len(listed) == 1
    assert listed[0].size_bytes == 99
    assert listed[0].content_sha256 == "z"


async def test_get_and_delete(exercises, files):
    ex_id = await _make_exercise(exercises)
    rec = await files.create(
        exercise_id=ex_id, filename="a.csv", content_sha256="x", size_bytes=10
    )
    assert (await files.get(rec.id)).filename == "a.csv"
    await files.delete(rec.id)
    assert await files.get(rec.id) is None
    assert await files.list_for_exercise(ex_id) == []


async def test_rows_cascade_when_exercise_deleted(exercises, files):
    ex_id = await _make_exercise(exercises)
    await files.create(exercise_id=ex_id, filename="a.csv", content_sha256="x", size_bytes=10)
    await exercises.delete(ex_id)
    assert await files.list_for_exercise(ex_id) == []
