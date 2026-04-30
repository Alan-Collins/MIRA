"""Tests for new ProfileRepository query methods."""

from __future__ import annotations

from pathlib import Path

import pytest

from aibil.storage.profile_repository import ProfileRepository
from aibil.storage.sqlite import SqliteRepository


@pytest.fixture
async def db(tmp_path: Path):
    """Fully-migrated SQLite connection via SqliteRepository."""
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    yield r._db
    await r.close()


@pytest.fixture
def repo(db):
    return ProfileRepository(db)


# ---------------------------------------------------------------------------
# list_exercises_with_sessions
# ---------------------------------------------------------------------------


async def test_list_exercises_with_sessions_excludes_supervisor(db, repo) -> None:
    """Sessions with kind like 'supervisor%' are excluded; others are included."""
    await db.execute(
        "INSERT INTO exercises (kind, title, is_active, created_at, updated_at)"
        " VALUES ('ta_office_hours', 'Linked Lists', 1, '2024-01-01', '2024-01-01')"
    )
    await db.execute("SELECT last_insert_rowid()")
    async with db.execute("SELECT last_insert_rowid()") as cur:
        row = await cur.fetchone()
    ex_id = row[0]

    # student session (should appear)
    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('office-1', 'student', 'alice', ?, '2024-01-02')",
        (ex_id,),
    )
    # supervisor session for same user (should NOT influence presence)
    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('sup-1', 'supervisor_standalone', 'alice', ?, '2024-01-03')",
        (ex_id,),
    )
    await db.commit()

    results = await repo.list_exercises_with_sessions("alice")
    assert len(results) == 1
    assert results[0]["id"] == ex_id
    assert results[0]["title"] == "Linked Lists"


async def test_list_exercises_with_sessions_ordered_by_recency(db, repo) -> None:
    """Exercises are returned most recent first based on last session date."""
    for title, created in [("Old Exercise", "2024-01-01"), ("New Exercise", "2024-02-01")]:
        await db.execute(
            "INSERT INTO exercises (kind, title, is_active, created_at, updated_at)"
            " VALUES ('ta_office_hours', ?, 1, ?, ?)",
            (title, created, created),
        )
    async with db.execute(
        "SELECT id, title FROM exercises ORDER BY created_at"
    ) as cur:
        rows = await cur.fetchall()
    old_id, new_id = rows[0][0], rows[1][0]

    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('sess-old', 'student', 'alice', ?, '2024-01-10')",
        (old_id,),
    )
    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('sess-new', 'student', 'alice', ?, '2024-02-10')",
        (new_id,),
    )
    await db.commit()

    results = await repo.list_exercises_with_sessions("alice")
    assert len(results) == 2
    assert results[0]["title"] == "New Exercise"
    assert results[1]["title"] == "Old Exercise"


async def test_list_exercises_with_sessions_empty(db, repo) -> None:
    """Returns empty list when user has no sessions."""
    results = await repo.list_exercises_with_sessions("nobody")
    assert results == []


# ---------------------------------------------------------------------------
# get_latest_session_summary_for_exercise
# ---------------------------------------------------------------------------


async def test_get_latest_session_summary_for_exercise_returns_most_recent(db, repo) -> None:
    """Returns the most recently-inserted summary for the exercise."""
    await db.execute(
        "INSERT INTO exercises (kind, title, is_active, created_at, updated_at)"
        " VALUES ('ta_office_hours', 'Recursion', 1, '2024-01-01', '2024-01-01')"
    )
    async with db.execute("SELECT last_insert_rowid()") as cur:
        ex_id = (await cur.fetchone())[0]

    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('sess-a', 'student', 'alice', ?, '2024-01-01')",
        (ex_id,),
    )
    # Two summaries for the same conv_id/exercise; most recently inserted wins
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-a', 'alice', 'TA', 'sid-1', 'First summary', '2024-01-02')"
    )
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-a', 'alice', 'TA', 'sid-2', 'Second summary', '2024-01-03')"
    )
    await db.commit()

    result = await repo.get_latest_session_summary_for_exercise("alice", ex_id)
    assert result == "Second summary"


async def test_get_latest_session_summary_for_exercise_returns_none_when_missing(db, repo) -> None:
    """Returns None when no summary exists for the exercise."""
    result = await repo.get_latest_session_summary_for_exercise("alice", 999)
    assert result is None
