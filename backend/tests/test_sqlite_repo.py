"""SqliteRepository: sessions, messages, parent-child, clear."""

from __future__ import annotations

from pathlib import Path

import pytest

from aibil.storage.sqlite import SqliteRepository


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    try:
        yield r
    finally:
        await r.close()


async def test_ensure_and_get_session(repo: SqliteRepository) -> None:
    s = await repo.ensure_session("main-a", kind="student", parent_conv_id=None)
    assert s.conv_id == "main-a" and s.kind == "student" and s.parent_conv_id is None
    again = await repo.ensure_session("main-a", kind="student", parent_conv_id=None)
    assert again.created_at == s.created_at  # idempotent


async def test_parent_child_sessions(repo: SqliteRepository) -> None:
    await repo.ensure_session("main-a", kind="student", parent_conv_id=None)
    child = await repo.ensure_session("supervisor-x", kind="supervisor", parent_conv_id="main-a")
    assert child.parent_conv_id == "main-a"


async def test_append_and_list_messages(repo: SqliteRepository) -> None:
    await repo.ensure_session("main-a", kind="student", parent_conv_id=None)
    await repo.append_message("main-a", "user", "hello")
    await repo.append_message("main-a", "assistant", "hi there")
    msgs = await repo.list_messages("main-a")
    assert [m.role for m in msgs] == ["user", "assistant"]
    assert [m.content for m in msgs] == ["hello", "hi there"]


async def test_clear_messages_keeps_session(repo: SqliteRepository) -> None:
    await repo.ensure_session("main-a", kind="student", parent_conv_id=None)
    await repo.append_message("main-a", "user", "hi")
    await repo.clear_messages("main-a")
    assert await repo.list_messages("main-a") == []
    assert (await repo.get_session("main-a")) is not None


async def test_get_session_missing(repo: SqliteRepository) -> None:
    assert await repo.get_session("nope") is None
