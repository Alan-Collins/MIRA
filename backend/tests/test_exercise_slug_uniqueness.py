"""The partial unique index on (course_run_id, slug) for real exercises.

An exercise's slug is its identity in a course package. Two real exercises in one
run sharing a slug make the package un-importable — and, because the exporter
names files by slug, silently collide their data files and setup scripts inside
the ZIP. The route check is the manager-facing guard; this index is the backstop
for every other write path.

It is deliberately partial: a *test draft* copies its source exercise's slug on
purpose, and a user-scoped custom exercise is not part of the run's package.

It is also created after ``schema.sql`` rather than in it, because a database
that already holds duplicates must still open — the app logs and carries on, and
the route check keeps the count from growing.
"""

from __future__ import annotations

from pathlib import Path

import aiosqlite
import pytest

from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


async def _seed_runs(repo: SqliteRepository) -> None:
    courses = CourseRepository(repo._conn)
    template = await courses.create_template(
        template_uid="tmpl", slug="intro", title="Intro"
    )
    for run_uid, slug, title in [
        ("run", "intro-spring", "Intro Spring"),
        ("run-2", "intro-fall", "Intro Fall"),
    ]:
        await courses.create_run(
            run_uid=run_uid, template_id=template.id, slug=slug, title=title
        )


@pytest.fixture
async def repo(tmp_path: Path):
    sqlite_repo = SqliteRepository(tmp_path / "test.sqlite")
    await sqlite_repo.connect()
    await _seed_runs(sqlite_repo)
    try:
        yield sqlite_repo
    finally:
        await sqlite_repo.close()


async def _exercise(repo: SqliteRepository, **over):
    return await ExerciseRepository(repo._conn).create(
        **{
            "exercise_uid": "ex-1",
            "kind": "pair_coding",
            "title": "Drill",
            "slug": "drill",
            "course_run_id": 1,
            **over,
        }
    )


async def test_two_real_exercises_in_one_run_cannot_share_a_slug(
    repo: SqliteRepository,
) -> None:
    await _exercise(repo)
    with pytest.raises(aiosqlite.IntegrityError):
        await _exercise(repo, exercise_uid="ex-2", title="Other")


async def test_index_allows_test_drafts_other_runs_and_null_slugs(
    repo: SqliteRepository,
) -> None:
    await _exercise(repo)
    # A test draft of that exercise — same slug, on purpose.
    await _exercise(repo, exercise_uid="ex-2", is_test_draft=True)
    # The same slug under a different run.
    await _exercise(repo, exercise_uid="ex-3", course_run_id=2)
    # Slugless exercises (pre-course-run rows) never collide with each other.
    await _exercise(repo, exercise_uid="ex-4", slug=None)
    await _exercise(repo, exercise_uid="ex-5", slug=None)


async def test_existing_duplicates_do_not_block_startup(
    tmp_path: Path, caplog
) -> None:
    """A deployment that already collected duplicates must still boot: the index is
    skipped with a warning naming the collision, never by rewriting a manager's slugs."""
    dirty = SqliteRepository(tmp_path / "dirty.sqlite")
    await dirty.connect()
    try:
        await _seed_runs(dirty)
        await dirty._conn.execute("DROP INDEX IF EXISTS ux_exercises_course_run_slug")
        await _exercise(dirty)
        await _exercise(dirty, exercise_uid="ex-2", title="Other")
    finally:
        await dirty.close()

    reopened = SqliteRepository(tmp_path / "dirty.sqlite")
    with caplog.at_level("WARNING"):
        await reopened.connect()
    try:
        async with reopened._conn.execute("SELECT COUNT(*) FROM exercises") as cur:
            assert (await cur.fetchone())[0] == 2
        assert "drill" in caplog.text
    finally:
        await reopened.close()
