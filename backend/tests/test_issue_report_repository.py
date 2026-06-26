"""IssueReportRepository storage behavior."""

from __future__ import annotations

from pathlib import Path

import pytest

from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.issue_report_repository import IssueReportRepository
from mira.storage.sqlite import SqliteRepository
from .conftest import seed_users


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "issue_reports.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"))
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
async def exercise_repo(sqlite_repo: SqliteRepository) -> ExerciseRepository:
    return ExerciseRepository(sqlite_repo._conn)


@pytest.fixture
async def issue_repo(sqlite_repo: SqliteRepository) -> IssueReportRepository:
    return IssueReportRepository(sqlite_repo._conn)


async def test_create_list_and_mark_issue_report_read_unread(
    sqlite_repo: SqliteRepository,
    exercise_repo: ExerciseRepository,
    issue_repo: IssueReportRepository,
):
    ex = await exercise_repo.create(kind="pair_coding", title="Pair Drill")
    await sqlite_repo.ensure_session("pair-report-1", "pair_coder", user_id=1)
    await sqlite_repo.set_session_exercise("pair-report-1", ex.id)

    created = await issue_repo.create(
        user_id=1,
        exercise_id=ex.id,
        conv_id="pair-report-1",
        topic_uid=None,
        title="Runtime error",
        description=None,
    )
    assert created.id > 0
    assert created.read_at is None

    reports = await issue_repo.list_reports()
    assert [report.id for report in reports] == [created.id]
    assert reports[0].exercise_title == "Pair Drill"
    assert reports[0].username == "alice"
    assert await issue_repo.count_unread() == 1

    read = await issue_repo.set_read(created.id, read=True)
    assert read is not None
    assert read.read_at is not None
    assert await issue_repo.count_unread() == 0

    unread = await issue_repo.set_read(created.id, read=False)
    assert unread is not None
    assert unread.read_at is None
    assert await issue_repo.count_unread() == 1
