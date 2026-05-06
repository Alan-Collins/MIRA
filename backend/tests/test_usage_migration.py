"""Tests for llm_usage schema migration."""

from __future__ import annotations

import aiosqlite
import pytest

from mira.storage.sqlite import run_migrations


@pytest.mark.asyncio
async def test_migration_preserves_existing_data(tmp_path):
    db_path = tmp_path / "test.db"
    async with aiosqlite.connect(db_path) as conn:
        await conn.execute("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                token_version INTEGER NOT NULL DEFAULT 0
            )
        """)
        await conn.execute(
            "INSERT INTO users (id, username, password_hash, role) VALUES (1, 'alice', 'x', 'user')"
        )
        await conn.execute("""
            CREATE TABLE llm_usage (
                user_id INTEGER NOT NULL REFERENCES users(id),
                date TEXT NOT NULL,
                input_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, date)
            )
        """)
        await conn.execute(
            "INSERT INTO llm_usage (user_id, date, input_tokens, output_tokens) VALUES (1, '2025-01-01', 100, 50)"
        )
        await conn.commit()

        await run_migrations(conn)

        async with conn.execute("PRAGMA table_info(llm_usage)") as cur:
            cols = {row[1] for row in await cur.fetchall()}
        assert "model" in cols
        assert "cache_read_tokens" in cols
        assert "cache_creation_tokens" in cols

        async with conn.execute(
            "SELECT user_id, date, model, input_tokens, output_tokens FROM llm_usage"
        ) as cur:
            rows = await cur.fetchall()
        assert len(rows) == 1
        assert rows[0] == (1, "2025-01-01", "", 100, 50)


@pytest.mark.asyncio
async def test_migration_is_idempotent(tmp_path):
    db_path = tmp_path / "test.db"
    async with aiosqlite.connect(db_path) as conn:
        await conn.execute("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                token_version INTEGER NOT NULL DEFAULT 0
            )
        """)
        await conn.execute("""
            CREATE TABLE llm_usage (
                user_id               INTEGER NOT NULL REFERENCES users(id),
                date                  TEXT NOT NULL,
                model                 TEXT NOT NULL DEFAULT '',
                input_tokens          INTEGER NOT NULL DEFAULT 0,
                output_tokens         INTEGER NOT NULL DEFAULT 0,
                cache_read_tokens     INTEGER NOT NULL DEFAULT 0,
                cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, date, model)
            )
        """)
        await conn.commit()

        # Should not raise
        await run_migrations(conn)
