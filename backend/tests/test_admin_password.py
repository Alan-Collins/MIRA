"""TDD tests for admin password enforcement and minimum password length."""

from __future__ import annotations

from pathlib import Path

import pytest

from mira.auth.repository import UserRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    try:
        yield r
    finally:
        await r.close()


async def test_ensure_admin_requires_password_on_first_run(sqlite_repo: SqliteRepository):
    repo = UserRepository(sqlite_repo._conn)
    with pytest.raises(RuntimeError, match="MIRA_ADMIN_PASSWORD"):
        await repo.initialize(admin_password=None)


async def test_ensure_admin_requires_minimum_length(sqlite_repo: SqliteRepository):
    repo = UserRepository(sqlite_repo._conn)
    with pytest.raises(RuntimeError, match="12 characters"):
        await repo.initialize(admin_password="tooshort11x")  # 11 chars


async def test_ensure_admin_succeeds_with_strong_password(sqlite_repo: SqliteRepository):
    repo = UserRepository(sqlite_repo._conn)
    await repo.initialize(admin_password="StrongPassword1")
    admin = await repo.get_by_username("admin")
    assert admin is not None
    assert admin.role == "manager"


async def test_ensure_admin_skips_check_when_admin_exists(sqlite_repo: SqliteRepository):
    repo = UserRepository(sqlite_repo._conn)
    await repo.initialize(admin_password="StrongPassword1")
    # Second call with no password should not raise — admin already exists
    await repo.initialize(admin_password=None)


async def test_create_user_rejects_short_password(sqlite_repo: SqliteRepository):
    repo = UserRepository(sqlite_repo._conn)
    await repo.initialize(admin_password="StrongPassword1")
    with pytest.raises(ValueError, match="12 characters"):
        await repo.create_user("testuser", "tooshort11x", "user")  # 11 chars


async def test_create_user_accepts_12_char_password(sqlite_repo: SqliteRepository):
    repo = UserRepository(sqlite_repo._conn)
    await repo.initialize(admin_password="StrongPassword1")
    user = await repo.create_user("testuser", "exactly12chr", "user")  # exactly 12
    assert user.username == "testuser"
