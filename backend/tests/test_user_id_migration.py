"""A1: migration that rewires username-keyed user_id columns to users.id INTEGER + FK.

Builds an old-shape DB (user_id columns declared TEXT, keyed by username or
numeric-id-as-text), runs the full connect() upgrade path, and asserts rows are
rewired to numeric ids, orphans are handled (nulled where nullable, dropped where
NOT NULL), dependent rows are not left dangling, and FK integrity holds.
"""

from __future__ import annotations

import aiosqlite
import pytest

from mira.storage.sqlite import SqliteRepository


# Minimal old-shape DDL: user_id columns are TEXT (the pre-A1 username scheme).
_OLD_SCHEMA = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    hashed_password TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user',
    preferred_name TEXT,
    token_version INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE sessions (
    conv_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    parent_conv_id TEXT,
    user_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    ts TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (conv_id) REFERENCES sessions(conv_id)
);

CREATE TABLE session_summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    persona_name TEXT NOT NULL,
    session_id TEXT NOT NULL,
    summary_text TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE learning_evidence_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_uid TEXT NOT NULL UNIQUE,
    user_id TEXT NOT NULL,
    course_run_id INTEGER,
    objective_id INTEGER,
    exercise_id INTEGER,
    conv_id TEXT,
    session_id TEXT,
    status TEXT NOT NULL,
    evidence_kind TEXT NOT NULL,
    evidence_excerpt TEXT NOT NULL,
    interpretation TEXT NOT NULL,
    confidence TEXT NOT NULL,
    source_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE manager_concerns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    category TEXT NOT NULL,
    topic TEXT,
    status TEXT NOT NULL,
    severity TEXT NOT NULL,
    description TEXT NOT NULL,
    first_conv_id TEXT NOT NULL,
    latest_conv_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE manager_concern_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    concern_id INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    description TEXT NOT NULL,
    evidence_excerpt TEXT NOT NULL,
    conv_id TEXT NOT NULL,
    exercise_id INTEGER,
    created_at TEXT NOT NULL,
    FOREIGN KEY (concern_id) REFERENCES manager_concerns(id)
);

CREATE TABLE exercises (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    created_by_user_id TEXT,
    target_user_id TEXT
);
"""


async def _seed_old_db(path) -> None:
    async with aiosqlite.connect(path) as conn:
        await conn.executescript(_OLD_SCHEMA)
        now = "2026-01-01T00:00:00+00:00"
        await conn.executemany(
            "INSERT INTO users (id, username, hashed_password, role, created_at)"
            " VALUES (?, ?, 'x', 'user', ?)",
            [(1, "alice", now), (2, "bob", now)],
        )
        # sessions: username row, numeric-id-as-text row, and an orphan.
        await conn.executemany(
            "INSERT INTO sessions (conv_id, kind, user_id, created_at) VALUES (?, ?, ?, ?)",
            [
                ("conv_a", "student", "alice", now),
                ("conv_b", "pair_coder", "2", now),
                ("conv_ghost", "student", "ghost", now),
            ],
        )
        await conn.executemany(
            "INSERT INTO messages (conv_id, role, content, ts) VALUES (?, 'user', 'hi', ?)",
            [("conv_a", now), ("conv_b", now), ("conv_ghost", now)],
        )
        await conn.executemany(
            "INSERT INTO session_summaries"
            " (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
            " VALUES (?, ?, 'student', 's', 'summary', ?)",
            [("conv_a", "alice", now), ("conv_a", "ghost", now)],
        )
        await conn.execute(
            "INSERT INTO learning_evidence_events"
            " (event_uid, user_id, status, evidence_kind, evidence_excerpt,"
            "  interpretation, confidence, created_at)"
            " VALUES ('ev1', 'alice', 'mastered', 'direct', 'x', 'y', 'high', ?)",
            (now,),
        )
        # manager_concerns: alice (resolvable) + ghost (orphan, NOT NULL -> dropped),
        # with a concern_event hanging off the ghost concern to exercise cascade cleanup.
        await conn.execute(
            "INSERT INTO manager_concerns"
            " (id, user_id, category, status, severity, description, first_conv_id,"
            "  latest_conv_id, created_at, updated_at)"
            " VALUES (10, 'alice', 'stress', 'active', 'low', 'd', 'conv_a', 'conv_a', ?, ?)",
            (now, now),
        )
        await conn.execute(
            "INSERT INTO manager_concerns"
            " (id, user_id, category, status, severity, description, first_conv_id,"
            "  latest_conv_id, created_at, updated_at)"
            " VALUES (11, 'ghost', 'stress', 'active', 'low', 'd', 'conv_ghost', 'conv_ghost', ?, ?)",
            (now, now),
        )
        await conn.execute(
            "INSERT INTO manager_concern_events"
            " (concern_id, event_type, severity, description, evidence_excerpt, conv_id, created_at)"
            " VALUES (11, 'opened', 'low', 'd', 'x', 'conv_ghost', ?)",
            (now,),
        )
        await conn.execute(
            "INSERT INTO exercises (kind, title, created_at, updated_at, created_by_user_id, target_user_id)"
            " VALUES ('pair_coder', 'Ex', ?, ?, 'alice', NULL)",
            (now, now),
        )
        await conn.commit()


async def _column_type(conn, table, col):
    async with conn.execute(f"PRAGMA table_info({table})") as cur:
        for row in await cur.fetchall():
            if row[1] == col:
                return row[2]
    return None


@pytest.mark.asyncio
async def test_connect_rewires_user_ids_to_int_and_keeps_fk_valid(tmp_path):
    db_path = tmp_path / "old.db"
    await _seed_old_db(db_path)

    repo = SqliteRepository(db_path)
    await repo.connect()
    try:
        conn = repo._conn

        # Column type is now INTEGER for a representative table.
        assert (await _column_type(conn, "sessions", "user_id")).upper() == "INTEGER"

        # Username and numeric-id-as-text rows resolved; orphan session nulled (kept).
        async with conn.execute(
            "SELECT conv_id, user_id FROM sessions ORDER BY conv_id"
        ) as cur:
            sessions = dict(await cur.fetchall())
        assert sessions == {"conv_a": 1, "conv_b": 2, "conv_ghost": None}

        # Messages preserved (no session row was dropped -> no dangling conv_ids).
        async with conn.execute("SELECT COUNT(*) FROM messages") as cur:
            assert (await cur.fetchone())[0] == 3

        # session_summaries: alice rewired; ghost (NOT NULL) dropped.
        async with conn.execute(
            "SELECT user_id FROM session_summaries ORDER BY id"
        ) as cur:
            summaries = [r[0] for r in await cur.fetchall()]
        assert summaries == [1]

        async with conn.execute("SELECT user_id FROM learning_evidence_events") as cur:
            assert [r[0] for r in await cur.fetchall()] == [1]

        # manager_concerns: alice kept, ghost dropped; orphaned concern_event cleaned up.
        async with conn.execute("SELECT id, user_id FROM manager_concerns ORDER BY id") as cur:
            assert await cur.fetchall() == [(10, 1)]
        async with conn.execute("SELECT COUNT(*) FROM manager_concern_events") as cur:
            assert (await cur.fetchone())[0] == 0

        async with conn.execute(
            "SELECT created_by_user_id, target_user_id FROM exercises"
        ) as cur:
            assert await cur.fetchone() == (1, None)

        # Foreign-key integrity holds across the whole DB.
        async with conn.execute("PRAGMA foreign_key_check") as cur:
            assert await cur.fetchall() == []
    finally:
        await repo.close()


@pytest.mark.asyncio
async def test_migration_is_idempotent_on_reconnect(tmp_path):
    db_path = tmp_path / "old.db"
    await _seed_old_db(db_path)

    repo = SqliteRepository(db_path)
    await repo.connect()
    await repo.close()

    # Second connect on the already-migrated DB must be a no-op and not raise.
    repo2 = SqliteRepository(db_path)
    await repo2.connect()
    try:
        conn = repo2._conn
        assert (await _column_type(conn, "sessions", "user_id")).upper() == "INTEGER"
        async with conn.execute("SELECT conv_id, user_id FROM sessions ORDER BY conv_id") as cur:
            assert dict(await cur.fetchall()) == {"conv_a": 1, "conv_b": 2, "conv_ghost": None}
        async with conn.execute("PRAGMA foreign_key_check") as cur:
            assert await cur.fetchall() == []
    finally:
        await repo2.close()
