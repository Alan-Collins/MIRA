"""Columns added to tables that `schema.sql` only ever creates `IF NOT EXISTS`.

Every table in `schema.sql` is applied with `CREATE TABLE IF NOT EXISTS`, so a
table an earlier release created is never revisited: a column added to the file
afterwards exists only on databases built from scratch. Nothing warns about it —
the deployment starts cleanly and then raises `no such column` the first time
the new code touches the row.

These tests build each table at its pre-column shape and assert `connect()`
closes the gap, which is the only place the guarantee can be checked.
"""

from __future__ import annotations

import aiosqlite
import pytest

from mira.storage.sqlite import SqliteRepository

# table -> (legacy CREATE, columns a current build must find on it)
_LEGACY_TABLES: dict[str, tuple[str, list[str]]] = {
    "student_objective_states": (
        """
        CREATE TABLE student_objective_states (
            user_id INTEGER NOT NULL,
            course_run_id INTEGER NOT NULL,
            objective_id INTEGER NOT NULL,
            current_status TEXT NOT NULL,
            trend TEXT NOT NULL,
            latest_evidence_event_id INTEGER,
            mastered_at TEXT,
            regressed_at TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, course_run_id, objective_id)
        )
        """,
        ["pending_unassisted"],
    ),
    "student_criterion_states": (
        """
        CREATE TABLE student_criterion_states (
            user_id INTEGER NOT NULL,
            course_run_id INTEGER NOT NULL,
            objective_id INTEGER NOT NULL,
            criterion_id INTEGER NOT NULL,
            current_status TEXT NOT NULL,
            trend TEXT NOT NULL,
            latest_evidence_event_id INTEGER,
            mastered_at TEXT,
            regressed_at TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, course_run_id, criterion_id)
        )
        """,
        ["pending_unassisted"],
    ),
    "user_exercise_state": (
        """
        CREATE TABLE user_exercise_state (
            user_id INTEGER NOT NULL,
            exercise_id INTEGER NOT NULL,
            topic_uid TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL,
            archived_at TEXT,
            pinned INTEGER NOT NULL DEFAULT 0,
            display_title TEXT,
            manual_status TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, exercise_id, topic_uid)
        )
        """,
        ["review_flag_cleared_event_id"],
    ),
    "objective_mastery_criteria": (
        """
        CREATE TABLE objective_mastery_criteria (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            criterion_uid TEXT NOT NULL UNIQUE,
            objective_id INTEGER NOT NULL,
            position INTEGER NOT NULL,
            label TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (objective_id, position)
        )
        """,
        ["verb"],
    ),
    "objective_extraction_candidates": (
        """
        CREATE TABLE objective_extraction_candidates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            candidate_uid TEXT NOT NULL UNIQUE,
            course_run_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        ["seed_origin_json"],
    ),
    "sessions": (
        """
        CREATE TABLE sessions (
            conv_id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            parent_conv_id TEXT,
            user_id INTEGER,
            created_at TEXT NOT NULL,
            pipeline_status TEXT,
            last_summarized_message_id INTEGER NOT NULL DEFAULT 0
        )
        """,
        ["sweep_settled_message_id"],
    ),
    "exercises": (
        """
        CREATE TABLE exercises (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            exercise_uid TEXT,
            course_run_id INTEGER,
            slug TEXT,
            target_user_id INTEGER,
            is_test_draft INTEGER NOT NULL DEFAULT 0,
            title TEXT NOT NULL,
            kind TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        ["completion_criterion_uids_json", "prediction_items_json", "evidence_scope_json"],
    ),
    "course_modules": (
        """
        CREATE TABLE course_modules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            module_uid TEXT NOT NULL UNIQUE,
            course_run_id INTEGER NOT NULL,
            slug TEXT NOT NULL,
            title TEXT NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            starts_at TEXT,
            ends_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(course_run_id, slug)
        )
        """,
        ["language", "runner_image_id"],
    ),
}


async def _columns(repo: SqliteRepository, table: str) -> set[str]:
    async with repo._conn.execute(f"PRAGMA table_info({table})") as cur:
        return {row[1] for row in await cur.fetchall()}


@pytest.mark.parametrize("table", sorted(_LEGACY_TABLES))
async def test_connect_adds_columns_missing_from_a_legacy_table(tmp_path, table):
    legacy_sql, wanted = _LEGACY_TABLES[table]
    db = tmp_path / f"{table}.db"
    conn = await aiosqlite.connect(db)
    await conn.execute(legacy_sql)
    await conn.commit()
    await conn.close()

    repo = SqliteRepository(db)
    try:
        await repo.connect()
        columns = await _columns(repo, table)
    finally:
        # Always close: a connect() that raises still leaves aiosqlite's
        # non-daemon worker thread alive, which hangs the whole pytest run at
        # exit rather than reporting the failure.
        await repo.close()

    assert set(wanted) <= columns, f"{table} still missing {set(wanted) - columns}"


async def test_migration_preserves_existing_rows(tmp_path):
    """ADD COLUMN must backfill, not drop: the defaults are what make the
    migration a one-statement affair rather than a rebuild."""
    db = tmp_path / "rows.db"
    conn = await aiosqlite.connect(db)
    await conn.execute(_LEGACY_TABLES["student_objective_states"][0])
    await conn.execute(
        "INSERT INTO student_objective_states (user_id, course_run_id, objective_id,"
        " current_status, trend, latest_evidence_event_id, updated_at)"
        " VALUES (7, 1, 3, 'partial', 'improving', NULL, '2026-01-01T00:00:00+00:00')"
    )
    await conn.commit()
    await conn.close()

    repo = SqliteRepository(db)
    try:
        await repo.connect()
        async with repo._conn.execute(
            "SELECT user_id, current_status, pending_unassisted"
            " FROM student_objective_states"
        ) as cur:
            rows = await cur.fetchall()
    finally:
        await repo.close()

    assert rows == [(7, "partial", 0)]
