"""E1 — widening `student_learning_notes.kind` to admit `observation`.

The highest-risk change in the UAT defect work, because it is the only one that
rebuilds a table holding live data. `schema.sql` is applied with
`CREATE TABLE IF NOT EXISTS`, so editing the CHECK there does nothing to a database
an earlier release already created, and SQLite cannot `ALTER` a CHECK. Without this
migration, every summarisation pass that emits a freeform observation raises
IntegrityError at note persistence — and 43 of 51 summaries in the UAT corpus emit
one, so that is the common path, not an edge case.

Every test here builds the *old* schema first. A migration proved only against a
fresh database proves nothing.
"""

from __future__ import annotations

from pathlib import Path

import aiosqlite
import pytest

from mira.storage.sqlite import SCHEMA_PATH, SqliteRepository

_OLD_KINDS = "'anchor', 'misconception', 'open_thread'"


async def _build_legacy_db(path: Path, *, rows: list[tuple[str, str]] = ()) -> None:
    """A database whose notes table predates the `observation` kind."""
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    # Rewrite the CHECK back to what the released schema had.
    new_check = schema[schema.index("CREATE TABLE IF NOT EXISTS student_learning_notes"):]
    new_check = new_check[:new_check.index(");") + 2]
    legacy = new_check
    for kind in ("'observation'",):
        legacy = legacy.replace(f"{_OLD_KINDS}, {kind}", _OLD_KINDS)
    assert "observation" not in legacy, "failed to reconstruct the legacy CHECK"
    schema = schema.replace(new_check, legacy)

    async with aiosqlite.connect(path) as db:
        await db.executescript(schema)
        await db.execute(
            "INSERT INTO users (id, username, hashed_password, role, created_at)"
            " VALUES (1, 'alice', 'x', 'user', '2024-01-01T00:00:00')"
        )
        for index, (kind, body) in enumerate(rows):
            await db.execute(
                "INSERT INTO student_learning_notes"
                " (note_uid, user_id, kind, body, created_at, updated_at)"
                " VALUES (?, 1, ?, ?, '2024-01-01T00:00:00', '2024-01-01T00:00:00')",
                (f"note_{index}", kind, body),
            )
        await db.commit()


async def _note_kinds_check(conn) -> str:
    async with conn.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'student_learning_notes'"
    ) as cur:
        row = await cur.fetchone()
    return row[0]


async def test_the_legacy_check_actually_rejects_observation(tmp_path) -> None:
    """Guards the fixture: if this ever passes, the rest of the file is vacuous."""
    db_path = tmp_path / "legacy.sqlite"
    await _build_legacy_db(db_path)
    async with aiosqlite.connect(db_path) as db:
        with pytest.raises(aiosqlite.IntegrityError):
            await db.execute(
                "INSERT INTO student_learning_notes"
                " (note_uid, user_id, kind, body, created_at, updated_at)"
                " VALUES ('n', 1, 'observation', 'b', 't', 't')"
            )


async def test_connect_widens_the_check_on_an_existing_database(tmp_path) -> None:
    db_path = tmp_path / "legacy.sqlite"
    await _build_legacy_db(db_path)

    repo = SqliteRepository(db_path)
    await repo.connect()
    try:
        await repo._conn.execute(
            "INSERT INTO student_learning_notes"
            " (note_uid, user_id, kind, body, created_at, updated_at)"
            " VALUES ('n_obs', 1, 'observation', 'an observation', 't', 't')"
        )
        await repo._conn.commit()
        async with repo._conn.execute(
            "SELECT kind FROM student_learning_notes WHERE note_uid = 'n_obs'"
        ) as cur:
            assert (await cur.fetchone())[0] == "observation"
    finally:
        await repo.close()


async def test_the_migration_preserves_every_existing_row(tmp_path) -> None:
    """The rebuild copies live data. Losing a row here is losing a student's record."""
    db_path = tmp_path / "legacy.sqlite"
    await _build_legacy_db(db_path, rows=[
        ("anchor", "reaches for Java analogies"),
        ("open_thread", "wanted to revisit globbing"),
        ("misconception", "thinks > appends"),
    ])

    repo = SqliteRepository(db_path)
    await repo.connect()
    try:
        async with repo._conn.execute(
            "SELECT kind, body FROM student_learning_notes ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
        assert [r[0] for r in rows] == ["anchor", "open_thread", "misconception"]
        assert rows[0][1] == "reaches for Java analogies"
    finally:
        await repo.close()


async def test_the_migration_is_idempotent(tmp_path) -> None:
    """Every restart re-runs it. A second pass must be a no-op, not a second copy."""
    db_path = tmp_path / "legacy.sqlite"
    await _build_legacy_db(db_path, rows=[("anchor", "one anchor")])

    for _ in range(3):
        repo = SqliteRepository(db_path)
        await repo.connect()
        await repo.close()

    async with aiosqlite.connect(db_path) as db:
        async with db.execute("SELECT COUNT(*) FROM student_learning_notes") as cur:
            assert (await cur.fetchone())[0] == 1
        # And no orphaned rebuild table left behind.
        async with db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE name LIKE '%_rebuild'"
        ) as cur:
            assert (await cur.fetchone())[0] == 0


async def test_an_orphaned_rebuild_table_does_not_wedge_startup(tmp_path) -> None:
    """A crash mid-rebuild leaves the original table intact and a `_rebuild` behind.
    Left alone, the next start fails on CREATE TABLE and the server never comes up —
    turning a recoverable blip into an outage. The script drops it first."""
    db_path = tmp_path / "legacy.sqlite"
    await _build_legacy_db(db_path, rows=[("anchor", "survivor")])
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "CREATE TABLE student_learning_notes_rebuild (id INTEGER PRIMARY KEY)"
        )
        await db.commit()

    repo = SqliteRepository(db_path)
    await repo.connect()
    try:
        async with repo._conn.execute(
            "SELECT body FROM student_learning_notes"
        ) as cur:
            assert [r[0] for r in await cur.fetchall()] == ["survivor"]
        assert "observation" in await _note_kinds_check(repo._conn)
    finally:
        await repo.close()


async def test_a_fresh_database_already_admits_observation(tmp_path) -> None:
    repo = SqliteRepository(tmp_path / "fresh.sqlite")
    await repo.connect()
    try:
        assert "observation" in await _note_kinds_check(repo._conn)
    finally:
        await repo.close()
