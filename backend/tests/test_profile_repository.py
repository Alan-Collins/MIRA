"""Tests for new ProfileRepository query methods."""

from __future__ import annotations

from pathlib import Path

import pytest

from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository
from .conftest import seed_users


@pytest.fixture
async def db(tmp_path: Path):
    """Fully-initialised SQLite connection via SqliteRepository."""
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, "alice"))
    yield r._db
    await r.close()


@pytest.fixture
def repo(db):
    return ProfileRepository(db)


# ---------------------------------------------------------------------------
# list_exercises_with_sessions
# ---------------------------------------------------------------------------


async def test_list_exercises_with_sessions_excludes_mentor(db, repo) -> None:
    """Sessions with kind like 'mentor%' are excluded; others are included."""
    await db.execute(
        "INSERT INTO exercises (kind, title, created_at, updated_at)"
        " VALUES ('ta_office_hours', 'Linked Lists', '2024-01-01', '2024-01-01')"
    )
    await db.execute("SELECT last_insert_rowid()")
    async with db.execute("SELECT last_insert_rowid()") as cur:
        row = await cur.fetchone()
    ex_id = row[0]

    # student session (should appear)
    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('office-1', 'student', 1, ?, '2024-01-02')",
        (ex_id,),
    )
    # mentor session for same user (should NOT influence presence)
    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('sup-1', 'mentor_standalone', 1, ?, '2024-01-03')",
        (ex_id,),
    )
    await db.commit()

    results = await repo.list_exercises_with_sessions(1)
    assert len(results) == 1
    assert results[0]["id"] == ex_id
    assert results[0]["title"] == "Linked Lists"


async def test_list_exercises_with_sessions_ordered_by_recency(db, repo) -> None:
    """Exercises are returned most recent first based on last session date."""
    for title, created in [("Old Exercise", "2024-01-01"), ("New Exercise", "2024-02-01")]:
        await db.execute(
            "INSERT INTO exercises (kind, title, created_at, updated_at)"
            " VALUES ('ta_office_hours', ?, ?, ?)",
            (title, created, created),
        )
    async with db.execute(
        "SELECT id, title FROM exercises ORDER BY created_at"
    ) as cur:
        rows = await cur.fetchall()
    old_id, new_id = rows[0][0], rows[1][0]

    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('sess-old', 'student', 1, ?, '2024-01-10')",
        (old_id,),
    )
    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('sess-new', 'student', 1, ?, '2024-02-10')",
        (new_id,),
    )
    await db.commit()

    results = await repo.list_exercises_with_sessions(1)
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
        "INSERT INTO exercises (kind, title, created_at, updated_at)"
        " VALUES ('ta_office_hours', 'Recursion', '2024-01-01', '2024-01-01')"
    )
    async with db.execute("SELECT last_insert_rowid()") as cur:
        ex_id = (await cur.fetchone())[0]

    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('sess-a', 'student', 1, ?, '2024-01-01')",
        (ex_id,),
    )
    # Two summaries for the same conv_id/exercise; most recently inserted wins
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-a', 1, 'TA', 'sid-1', 'First summary', '2024-01-02')"
    )
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-a', 1, 'TA', 'sid-2', 'Second summary', '2024-01-03')"
    )
    await db.commit()

    result = await repo.get_latest_session_summary_for_exercise(1, ex_id)
    assert result == "Second summary"


async def test_get_latest_session_summary_for_exercise_returns_none_when_missing(db, repo) -> None:
    """Returns None when no summary exists for the exercise."""
    result = await repo.get_latest_session_summary_for_exercise(1, 999)
    assert result is None


async def test_get_latest_session_summary_returns_most_recent(db, repo) -> None:
    """Returns the most recently-inserted summary for the conversation."""
    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at)"
        " VALUES ('sess-a', 'student', 1, '2024-01-01')"
    )
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-a', 1, 'TA', 'sid-1', 'First summary', '2024-01-02')"
    )
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-a', 1, 'TA', 'sid-2', 'Second summary', '2024-01-03')"
    )
    await db.commit()

    assert await repo.get_latest_session_summary("sess-a") == "Second summary"


async def test_get_latest_session_summary_returns_none_when_missing(db, repo) -> None:
    """Returns None when the conversation has no summary."""
    assert await repo.get_latest_session_summary("nope") is None


# ---------------------------------------------------------------------------
# get_full_session_summary — every pass, not just the last
# ---------------------------------------------------------------------------


async def test_get_full_session_summary_joins_every_pass(db, repo) -> None:
    """Summarisation is incremental and each pass deliberately omits what an
    earlier pass already recorded, so the newest row alone can be a near-empty
    increment of a rich session. The whole record is every row in order."""
    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at)"
        " VALUES ('sess-a', 'student', 1, '2024-01-01')"
    )
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-a', 1, 'TA', 'sid-1', 'First summary', '2024-01-02')"
    )
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-a', 1, 'TA', 'sid-2', 'Second summary', '2024-01-03')"
    )
    await db.commit()

    result = await repo.get_full_session_summary("sess-a")
    assert result is not None
    assert "First summary" in result
    assert "Second summary" in result
    assert result.index("First summary") < result.index("Second summary")
    # Labelled, so a reader knows why the same session is described twice.
    assert "pass 1" in result.lower()
    assert "pass 2" in result.lower()


async def test_get_full_session_summary_leaves_a_single_pass_unadorned(db, repo) -> None:
    """One pass is the common case and needs no scaffolding around it."""
    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at)"
        " VALUES ('sess-a', 'student', 1, '2024-01-01')"
    )
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-a', 1, 'TA', 'sid-1', 'Only summary', '2024-01-02')"
    )
    await db.commit()

    assert await repo.get_full_session_summary("sess-a") == "Only summary"


async def test_get_full_session_summary_returns_none_when_missing(db, repo) -> None:
    assert await repo.get_full_session_summary("nope") is None


async def test_get_full_session_summary_for_exercise_covers_the_latest_session(
    db, repo
) -> None:
    """Exercise-scoped lookup: every pass of the student's most recent session for
    that exercise. Earlier attempts are separate sessions and stay separate — the
    student reaches them through their own Exercise History entries."""
    await db.execute(
        "INSERT INTO exercises (kind, title, created_at, updated_at)"
        " VALUES ('pair_coding', 'Loops', '2024-01-01', '2024-01-01')"
    )
    async with db.execute("SELECT last_insert_rowid()") as cur:
        ex_id = (await cur.fetchone())[0]

    for conv, created in (("sess-old", "2024-01-01"), ("sess-new", "2024-02-01")):
        await db.execute(
            "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
            " VALUES (?, 'pair_coder', 1, ?, ?)",
            (conv, ex_id, created),
        )
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-old', 1, 'pair_coder', 'sid-0', 'Old attempt', '2024-01-02')"
    )
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-new', 1, 'pair_coder', 'sid-1', 'New pass one', '2024-02-02')"
    )
    await db.execute(
        "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES ('sess-new', 1, 'pair_coder', 'sid-2', 'New pass two', '2024-02-03')"
    )
    await db.commit()

    result = await repo.get_full_session_summary_for_exercise(1, ex_id)
    assert result is not None
    assert "New pass one" in result
    assert "New pass two" in result
    assert "Old attempt" not in result


# ---------------------------------------------------------------------------
# list_popup_messages_for_parent — the popup transcript, for the parent's pass
# ---------------------------------------------------------------------------


async def _seed_session(db, conv_id: str, *, kind: str, parent: str | None = None,
                        archived: int = 0) -> None:
    await db.execute(
        "INSERT INTO sessions (conv_id, kind, parent_conv_id, user_id, archived, created_at)"
        " VALUES (?, ?, ?, 1, ?, '2024-01-01T00:00:00')",
        (conv_id, kind, parent, archived),
    )
    await db.commit()


async def _seed_message(db, conv_id: str, *, role: str, content: str, ts: str,
                        hidden: int = 0) -> None:
    await db.execute(
        "INSERT INTO messages (conv_id, role, content, ts, hidden) VALUES (?, ?, ?, ?, ?)",
        (conv_id, role, content, ts, hidden),
    )
    await db.commit()


async def test_list_popup_messages_returns_children_in_time_order(db, repo) -> None:
    await _seed_session(db, "conv-1", kind="student")
    await _seed_session(db, "mentor-p1", kind="mentor", parent="conv-1")
    await _seed_session(db, "mentor-p2", kind="mentor", parent="conv-1")
    await _seed_message(db, "mentor-p2", role="user", content="second popup",
                        ts="2024-01-01T00:20:00")
    await _seed_message(db, "mentor-p1", role="user", content="first popup",
                        ts="2024-01-01T00:10:00")

    rows = await repo.list_popup_messages_for_parent("conv-1")
    assert [(r["conv_id"], r["message"].content) for r in rows] == [
        ("mentor-p1", "first popup"),
        ("mentor-p2", "second popup"),
    ]
    assert rows[0]["message"].role == "user"


async def test_list_popup_messages_excludes_other_parents_and_archived(db, repo) -> None:
    await _seed_session(db, "conv-1", kind="student")
    await _seed_session(db, "conv-2", kind="student")
    await _seed_session(db, "mentor-mine", kind="mentor", parent="conv-1")
    await _seed_session(db, "mentor-theirs", kind="mentor", parent="conv-2")
    await _seed_session(db, "mentor-gone", kind="mentor", parent="conv-1", archived=1)
    await _seed_message(db, "mentor-mine", role="user", content="mine", ts="t1")
    await _seed_message(db, "mentor-theirs", role="user", content="theirs", ts="t2")
    await _seed_message(db, "mentor-gone", role="user", content="archived", ts="t3")

    rows = await repo.list_popup_messages_for_parent("conv-1")
    assert [r["message"].content for r in rows] == ["mine"]


async def test_list_popup_messages_keeps_hidden_flag(db, repo) -> None:
    await _seed_session(db, "conv-1", kind="student")
    await _seed_session(db, "mentor-p1", kind="mentor", parent="conv-1")
    await _seed_message(db, "mentor-p1", role="assistant", content="seed", ts="t1", hidden=1)

    rows = await repo.list_popup_messages_for_parent("conv-1")
    assert rows[0]["message"].hidden is True


async def test_list_popup_messages_empty_without_popups(db, repo) -> None:
    await _seed_session(db, "conv-1", kind="student")
    assert await repo.list_popup_messages_for_parent("conv-1") == []
