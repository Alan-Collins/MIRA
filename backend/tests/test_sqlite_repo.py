"""SqliteRepository: sessions, messages, parent-child, clear."""

from __future__ import annotations

from pathlib import Path

import pytest

from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    try:
        yield r
    finally:
        await r.close()


async def test_ensure_and_get_session(repo: SqliteRepository) -> None:
    s = await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    assert s.conv_id == "office_hours-a" and s.kind == "student" and s.parent_conv_id is None
    again = await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    assert again.created_at == s.created_at  # idempotent


async def test_parent_child_sessions(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    child = await repo.ensure_session("mentor-x", kind="mentor", parent_conv_id="office_hours-a")
    assert child.parent_conv_id == "office_hours-a"


async def test_append_and_list_messages(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.append_message("office_hours-a", "user", "hello")
    await repo.append_message("office_hours-a", "assistant", "hi there")
    msgs = await repo.list_messages("office_hours-a")
    assert [m.role for m in msgs] == ["user", "assistant"]
    assert [m.content for m in msgs] == ["hello", "hi there"]


async def test_clear_messages_keeps_session(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.append_message("office_hours-a", "user", "hi")
    await repo.clear_messages("office_hours-a")
    assert await repo.list_messages("office_hours-a") == []
    assert (await repo.get_session("office_hours-a")) is not None


async def test_get_session_missing(repo: SqliteRepository) -> None:
    assert await repo.get_session("nope") is None


# ---------------------------------------------------------------------------
# Session archiving methods
# ---------------------------------------------------------------------------


async def test_set_session_exercise_updates_exercise_id(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.set_session_exercise("office_hours-a", 42)
    s = await repo.get_session("office_hours-a")
    assert s is not None
    assert s.exercise_id == 42


async def test_archive_session_sets_archived_and_reason(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.archive_session("office_hours-a", "student_reset")
    s = await repo.get_session("office_hours-a")
    assert s is not None
    assert s.archived is True
    assert s.archive_reason == "student_reset"


async def test_get_active_sessions_for_exercise_returns_non_archived(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.ensure_session("office_hours-b", kind="student", parent_conv_id=None)
    await repo.set_session_exercise("office_hours-a", 5)
    await repo.set_session_exercise("office_hours-b", 5)
    sessions = await repo.get_active_sessions_for_exercise(5)
    conv_ids = {s.conv_id for s in sessions}
    assert "office_hours-a" in conv_ids
    assert "office_hours-b" in conv_ids


async def test_get_active_sessions_for_exercise_excludes_archived(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.ensure_session("office_hours-b", kind="student", parent_conv_id=None)
    await repo.set_session_exercise("office_hours-a", 7)
    await repo.set_session_exercise("office_hours-b", 7)
    await repo.archive_session("office_hours-a", "student_reset")
    sessions = await repo.get_active_sessions_for_exercise(7)
    conv_ids = {s.conv_id for s in sessions}
    assert "office_hours-a" not in conv_ids
    assert "office_hours-b" in conv_ids


async def test_session_fields_fully_populated_after_archive(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.set_session_exercise("office_hours-a", 10)
    await repo.archive_session("office_hours-a", "exercise_edit")
    s = await repo.get_session("office_hours-a")
    assert s is not None
    assert s.exercise_id == 10
    assert s.archived is True
    assert s.archive_reason == "exercise_edit"


async def test_connect_migrates_existing_sessions_table(tmp_path: Path) -> None:
    # Simulate a pre-Step-3 database: sessions table without user_id column
    import aiosqlite
    db_path = tmp_path / "legacy.sqlite"
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "CREATE TABLE sessions "
            "(conv_id TEXT PRIMARY KEY, kind TEXT NOT NULL, "
            "parent_conv_id TEXT, created_at TEXT NOT NULL)"
        )
        await db.commit()

    repo = SqliteRepository(db_path)
    await repo.connect()

    session = await repo.ensure_session("office_hours-abc", "student", user_id="alice")
    assert session.user_id == "alice"
    await repo.close()


# ---------------------------------------------------------------------------
# Hidden message flag
# ---------------------------------------------------------------------------


async def test_append_message_default_not_hidden(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    m = await repo.append_message("office_hours-a", "user", "hello")
    assert m.hidden is False
    msgs = await repo.list_messages("office_hours-a")
    assert msgs[0].hidden is False


async def test_append_message_hidden_stored(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    m = await repo.append_message("office_hours-a", "user", "hi", hidden=True)
    assert m.hidden is True
    msgs = await repo.list_messages("office_hours-a")
    assert msgs[0].hidden is True


async def test_list_messages_returns_hidden_and_visible(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.append_message("office_hours-a", "user", "hidden greeting", hidden=True)
    await repo.append_message("office_hours-a", "assistant", "visible reply")
    msgs = await repo.list_messages("office_hours-a")
    assert len(msgs) == 2
    assert msgs[0].hidden is True
    assert msgs[1].hidden is False


# ---------------------------------------------------------------------------
# get_code_snapshot_for_exercise
# ---------------------------------------------------------------------------


async def test_get_code_snapshot_for_exercise_returns_snapshot(repo: SqliteRepository) -> None:
    await repo.ensure_session("pair-a", kind="pair_coder", parent_conv_id=None, user_id="alice")
    await repo.set_session_exercise("pair-a", 7)
    await repo.save_code_snapshot("pair-a", "python", "print('hello')")
    result = await repo.get_code_snapshot_for_exercise("alice", 7)
    assert result is not None
    lang, code = result
    assert lang == "python"
    assert code == "print('hello')"


async def test_get_code_snapshot_for_exercise_returns_none_when_no_session(repo: SqliteRepository) -> None:
    result = await repo.get_code_snapshot_for_exercise("alice", 99)
    assert result is None


async def test_get_code_snapshot_for_exercise_ignores_non_pair_coder_sessions(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None, user_id="alice")
    await repo.set_session_exercise("office_hours-a", 5)
    await repo.save_code_snapshot("office_hours-a", "python", "x = 1")
    result = await repo.get_code_snapshot_for_exercise("alice", 5)
    assert result is None


async def test_get_code_snapshot_for_exercise_returns_latest_of_multiple(repo: SqliteRepository) -> None:
    await repo.ensure_session("pair-old", kind="pair_coder", parent_conv_id=None, user_id="alice")
    await repo.set_session_exercise("pair-old", 3)
    await repo.save_code_snapshot("pair-old", "python", "old code")

    await repo.ensure_session("pair-new", kind="pair_coder", parent_conv_id=None, user_id="alice")
    await repo.set_session_exercise("pair-new", 3)
    await repo.save_code_snapshot("pair-new", "python", "new code")

    result = await repo.get_code_snapshot_for_exercise("alice", 3)
    assert result is not None
    assert result[1] == "new code"


# ---------------------------------------------------------------------------
# set_pipeline_status / get_user_running_pipeline
# ---------------------------------------------------------------------------


async def test_set_pipeline_status_running_and_query(repo: SqliteRepository) -> None:
    await repo.ensure_session("pair-x", kind="pair_coder", parent_conv_id=None, user_id="bob")
    await repo.set_pipeline_status("pair-x", "running")
    assert await repo.get_user_running_pipeline("bob") is True


async def test_set_pipeline_status_complete_not_running(repo: SqliteRepository) -> None:
    await repo.ensure_session("pair-x", kind="pair_coder", parent_conv_id=None, user_id="bob")
    await repo.set_pipeline_status("pair-x", "running")
    await repo.set_pipeline_status("pair-x", "complete")
    assert await repo.get_user_running_pipeline("bob") is False


async def test_get_user_running_pipeline_false_when_none(repo: SqliteRepository) -> None:
    assert await repo.get_user_running_pipeline("nobody") is False


async def test_get_user_running_pipeline_isolated_by_user(repo: SqliteRepository) -> None:
    await repo.ensure_session("pair-alice", kind="pair_coder", parent_conv_id=None, user_id="alice")
    await repo.set_pipeline_status("pair-alice", "running")
    assert await repo.get_user_running_pipeline("alice") is True
    assert await repo.get_user_running_pipeline("bob") is False
