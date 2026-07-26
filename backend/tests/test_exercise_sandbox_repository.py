"""Persistence for the derived sandbox file listing and its authored notes."""

from __future__ import annotations

import pytest

from mira.execution.sandbox_listing import SandboxFile
from mira.storage.exercise_sandbox_repository import ExerciseSandboxRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def repo(tmp_path):
    store = SqliteRepository(tmp_path / "t.db")
    await store.connect()
    await store._conn.execute(
        "INSERT INTO exercises (id, kind, title, created_at, updated_at)"
        " VALUES (1, 'pair_coding', 'T', '2024-01-01', '2024-01-01')"
    )
    await store._conn.commit()
    yield ExerciseSandboxRepository(store._conn)
    await store.close()


async def test_get_returns_none_before_anything_is_computed(repo):
    assert await repo.get(1) is None


async def test_save_and_get_round_trips_files(repo):
    files = [
        SandboxFile(name="logs", size_bytes=0, is_dir=True),
        SandboxFile(name="orders.csv", size_bytes=42),
    ]
    await repo.save(exercise_id=1, files=files, fingerprint="fp1")
    listing = await repo.get(1)
    assert listing.files == files
    assert listing.status == "ok"
    assert listing.fingerprint == "fp1"
    assert listing.computed_at


async def test_save_overwrites_the_previous_listing(repo):
    await repo.save(exercise_id=1, files=[SandboxFile("a.txt", 1)], fingerprint="fp1")
    await repo.save(exercise_id=1, files=[SandboxFile("b.txt", 2)], fingerprint="fp2")
    listing = await repo.get(1)
    assert [f.name for f in listing.files] == ["b.txt"]
    assert listing.fingerprint == "fp2"


async def test_save_none_records_an_unknown_listing(repo):
    """A failed probe must not read back as "the directory is empty"."""
    await repo.save(exercise_id=1, files=None, fingerprint="fp1")
    listing = await repo.get(1)
    assert listing.status == "unknown"
    assert listing.files == []


async def test_notes_survive_a_recomputed_listing(repo):
    await repo.save(exercise_id=1, files=[SandboxFile("orders.csv", 1)], fingerprint="fp1")
    await repo.set_notes(1, {"orders.csv": "One row per order"})
    await repo.save(exercise_id=1, files=[SandboxFile("orders.csv", 9)], fingerprint="fp2")
    listing = await repo.get(1)
    assert listing.notes == {"orders.csv": "One row per order"}
    assert listing.files[0].size_bytes == 9


async def test_set_notes_before_any_listing_creates_the_row(repo):
    await repo.set_notes(1, {"orders.csv": "seeded by setup"})
    listing = await repo.get(1)
    assert listing.notes == {"orders.csv": "seeded by setup"}
    assert listing.status == "unknown"


async def test_set_notes_replaces_the_whole_map(repo):
    await repo.set_notes(1, {"a": "one", "b": "two"})
    await repo.set_notes(1, {"a": "changed"})
    assert (await repo.get(1)).notes == {"a": "changed"}


async def test_listing_is_deleted_with_its_exercise(repo):
    await repo.save(exercise_id=1, files=[SandboxFile("a.txt", 1)], fingerprint="fp")
    await repo._conn.execute("PRAGMA foreign_keys = ON")
    await repo._conn.execute("DELETE FROM exercises WHERE id = 1")
    await repo._conn.commit()
    assert await repo.get(1) is None
