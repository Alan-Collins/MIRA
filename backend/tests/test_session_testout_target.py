"""The per-session test-out assessment target (objective under assessment)."""

from __future__ import annotations

from pathlib import Path

import pytest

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


async def test_session_defaults_to_no_testout_target(repo: SqliteRepository) -> None:
    await repo.ensure_session("testout-abc", kind="testout", user_id="1")
    session = await repo.get_session("testout-abc")
    assert session.testout_objective_id is None


async def test_set_and_clear_session_testout_objective(repo: SqliteRepository) -> None:
    await repo.ensure_session("testout-abc", kind="testout", user_id="1")
    await repo.set_session_testout_objective("testout-abc", 42)
    assert (await repo.get_session("testout-abc")).testout_objective_id == 42
    await repo.set_session_testout_objective("testout-abc", None)
    assert (await repo.get_session("testout-abc")).testout_objective_id is None
