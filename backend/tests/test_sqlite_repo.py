"""SqliteRepository: sessions, messages, parent-child, clear."""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import seed_users
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, 1), (2, 2))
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


async def test_archive_session_sets_archived(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.archive_session("office_hours-a")
    s = await repo.get_session("office_hours-a")
    assert s is not None
    assert s.archived is True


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
    await repo.archive_session("office_hours-a")
    sessions = await repo.get_active_sessions_for_exercise(7)
    conv_ids = {s.conv_id for s in sessions}
    assert "office_hours-a" not in conv_ids
    assert "office_hours-b" in conv_ids


async def test_session_fields_fully_populated_after_archive(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.set_session_exercise("office_hours-a", 10)
    await repo.archive_session("office_hours-a")
    s = await repo.get_session("office_hours-a")
    assert s is not None
    assert s.exercise_id == 10
    assert s.archived is True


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
    await repo.ensure_session("pair-a", kind="pair_coder", parent_conv_id=None, user_id=1)
    await repo.set_session_exercise("pair-a", 7)
    await repo.save_code_snapshot("pair-a", "python", "print('hello')")
    result = await repo.get_code_snapshot_for_exercise(1, 7)
    assert result is not None
    lang, code = result
    assert lang == "python"
    assert code == "print('hello')"


async def test_get_code_snapshot_for_exercise_returns_none_when_no_session(repo: SqliteRepository) -> None:
    result = await repo.get_code_snapshot_for_exercise(1, 99)
    assert result is None


async def test_get_code_snapshot_for_exercise_includes_broken_code(repo: SqliteRepository) -> None:
    """Broken code saves snapshots through the same `[CODE CHANGE]` path, and the
    student's fix is exactly what a debrief (or an inject-a-bug follow-up) wants."""
    await repo.ensure_session("broken-code-a", kind="broken_code", parent_conv_id=None, user_id=1)
    await repo.set_session_exercise("broken-code-a", 5)
    await repo.save_code_snapshot("broken-code-a", "python", "fixed = True")
    result = await repo.get_code_snapshot_for_exercise(1, 5)
    assert result == ("python", "fixed = True")


async def test_get_code_snapshot_for_exercise_includes_ai_assisted_dev(repo: SqliteRepository) -> None:
    """The aidev editor holds the student's probe script — their own writing."""
    await repo.ensure_session("aidev-a", kind="ai_assisted_dev", parent_conv_id=None, user_id=1)
    await repo.set_session_exercise("aidev-a", 6)
    await repo.save_code_snapshot("aidev-a", "bash", "./count.py sample.txt")
    result = await repo.get_code_snapshot_for_exercise(1, 6)
    assert result == ("bash", "./count.py sample.txt")


async def test_get_code_snapshot_for_exercise_ignores_read_only_editor_kinds(repo: SqliteRepository) -> None:
    """Office hours and predict & run give the student a read-only editor: what
    is in it was authored by the persona or the manager, never the student, so it
    is not "the student's code" and must not be returned as such."""
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None, user_id=1)
    await repo.set_session_exercise("office_hours-a", 8)
    await repo.save_code_snapshot("office_hours-a", "python", "x = 1")
    assert await repo.get_code_snapshot_for_exercise(1, 8) is None

    await repo.ensure_session("predict-run-a", kind="predict_run", parent_conv_id=None, user_id=1)
    await repo.set_session_exercise("predict-run-a", 9)
    await repo.save_code_snapshot("predict-run-a", "python", "print(1)")
    assert await repo.get_code_snapshot_for_exercise(1, 9) is None


async def test_get_code_snapshot_for_exercise_returns_latest_of_multiple(repo: SqliteRepository) -> None:
    await repo.ensure_session("pair-old", kind="pair_coder", parent_conv_id=None, user_id=1)
    await repo.set_session_exercise("pair-old", 3)
    await repo.save_code_snapshot("pair-old", "python", "old code")

    await repo.ensure_session("pair-new", kind="pair_coder", parent_conv_id=None, user_id=1)
    await repo.set_session_exercise("pair-new", 3)
    await repo.save_code_snapshot("pair-new", "python", "new code")

    result = await repo.get_code_snapshot_for_exercise(1, 3)
    assert result is not None
    assert result[1] == "new code"


# ---------------------------------------------------------------------------
# set_pipeline_status / get_user_running_pipeline
# ---------------------------------------------------------------------------


async def test_set_pipeline_status_running_and_query(repo: SqliteRepository) -> None:
    await repo.ensure_session("pair-x", kind="pair_coder", parent_conv_id=None, user_id=2)
    await repo.set_pipeline_status("pair-x", "running")
    assert await repo.get_user_running_pipeline(2) is True


async def test_set_pipeline_status_complete_not_running(repo: SqliteRepository) -> None:
    await repo.ensure_session("pair-x", kind="pair_coder", parent_conv_id=None, user_id=2)
    await repo.set_pipeline_status("pair-x", "running")
    await repo.set_pipeline_status("pair-x", "complete")
    assert await repo.get_user_running_pipeline(2) is False


async def test_get_user_running_pipeline_false_when_none(repo: SqliteRepository) -> None:
    assert await repo.get_user_running_pipeline("nobody") is False


async def test_get_user_running_pipeline_isolated_by_user(repo: SqliteRepository) -> None:
    await repo.ensure_session("pair-alice", kind="pair_coder", parent_conv_id=None, user_id=1)
    await repo.set_pipeline_status("pair-alice", "running")
    assert await repo.get_user_running_pipeline(1) is True
    assert await repo.get_user_running_pipeline(2) is False


# ---------------------------------------------------------------------------
# Incremental summarisation: last_summarized_message_id watermark + Message.id
# ---------------------------------------------------------------------------


async def test_append_message_returns_id_from_rowid(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    m1 = await repo.append_message("office_hours-a", "user", "first")
    m2 = await repo.append_message("office_hours-a", "assistant", "second")
    assert m1.id > 0
    assert m2.id > m1.id


async def test_list_messages_populates_id_in_insertion_order(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.append_message("office_hours-a", "user", "one")
    await repo.append_message("office_hours-a", "assistant", "two")
    await repo.append_message("office_hours-a", "user", "three")
    msgs = await repo.list_messages("office_hours-a")
    assert [m.content for m in msgs] == ["one", "two", "three"]
    assert msgs[0].id < msgs[1].id < msgs[2].id


async def test_get_last_summarized_message_id_defaults_to_zero(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    assert await repo.get_last_summarized_message_id("office_hours-a") == 0


async def test_get_last_summarized_message_id_returns_zero_for_unknown_session(
    repo: SqliteRepository,
) -> None:
    assert await repo.get_last_summarized_message_id("does-not-exist") == 0


async def test_set_and_get_last_summarized_message_id_round_trip(
    repo: SqliteRepository,
) -> None:
    await repo.ensure_session("office_hours-a", kind="student", parent_conv_id=None)
    await repo.set_last_summarized_message_id("office_hours-a", 42)
    assert await repo.get_last_summarized_message_id("office_hours-a") == 42
    # Advancing the watermark is monotonic in practice, but the API is a
    # plain UPDATE — it accepts any value the caller supplies.
    await repo.set_last_summarized_message_id("office_hours-a", 99)
    assert await repo.get_last_summarized_message_id("office_hours-a") == 99


# ---------------------------------------------------------------------------
# ensure_session race safety + greeting dedupe primitive
# ---------------------------------------------------------------------------


async def test_ensure_session_keeps_original_owner_on_repeat(repo):
    first = await repo.ensure_session("office_hours-dup", "student", user_id=1)
    second = await repo.ensure_session("office_hours-dup", "student", user_id=2)
    assert first.user_id == 1
    assert second.user_id == 1, "a second join must not steal ownership"


async def test_append_message_if_absent_inserts_into_empty_conversation(repo):
    await repo.ensure_session("office_hours-greet", "student", user_id=1)
    msg = await repo.append_message_if_absent("office_hours-greet", "user", "Hi, how can I help?", hidden=True)
    assert msg is not None
    stored = await repo.list_messages("office_hours-greet")
    assert len(stored) == 1
    assert stored[0].hidden is True


async def test_append_message_if_absent_noops_when_messages_exist(repo):
    await repo.ensure_session("office_hours-greet2", "student", user_id=1)
    await repo.append_message("office_hours-greet2", "user", "already here")
    msg = await repo.append_message_if_absent("office_hours-greet2", "user", "Hi, how can I help?", hidden=True)
    assert msg is None
    stored = await repo.list_messages("office_hours-greet2")
    assert len(stored) == 1, "duplicate greeting must not be appended"


# ---------------------------------------------------------------------------
# learning_signal flag (mentor standalone summarization gate)
# ---------------------------------------------------------------------------


async def test_learning_signal_defaults_off(repo):
    s = await repo.ensure_session("mentor-standalone-a", "mentor_standalone", user_id=1)
    assert s.learning_signal is False
    assert s.learning_signal_objective_slugs is None


async def test_set_learning_signal_sets_flag_and_slugs(repo):
    await repo.ensure_session("mentor-standalone-b", "mentor_standalone", user_id=1)
    await repo.set_learning_signal("mentor-standalone-b", ["loops", "recursion"])
    s = await repo.get_session("mentor-standalone-b")
    assert s.learning_signal is True
    assert s.learning_signal_objective_slugs == ["loops", "recursion"]


async def test_set_learning_signal_without_slugs_still_flags(repo):
    await repo.ensure_session("mentor-standalone-c", "mentor_standalone", user_id=1)
    await repo.set_learning_signal("mentor-standalone-c")
    s = await repo.get_session("mentor-standalone-c")
    assert s.learning_signal is True
    assert s.learning_signal_objective_slugs is None


async def test_set_learning_signal_is_monotonic_and_unions_slugs(repo):
    await repo.ensure_session("mentor-standalone-d", "mentor_standalone", user_id=1)
    await repo.set_learning_signal("mentor-standalone-d", ["loops"])
    await repo.set_learning_signal("mentor-standalone-d", ["loops", "pointers"])
    # A later call with no slugs must not clear the flag or the accumulated slugs.
    await repo.set_learning_signal("mentor-standalone-d")
    s = await repo.get_session("mentor-standalone-d")
    assert s.learning_signal is True
    assert s.learning_signal_objective_slugs == ["loops", "pointers"]
