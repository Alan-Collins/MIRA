"""The llm_usage rebuild that adds `batch` to the primary key.

`batch` cannot be bolted on with ADD COLUMN: it has to join the primary key, or
a batched call and a live one with the same (user, date, model, label) would
collapse into a single row and be priced at one rate. So the migration rebuilds
the table, which makes it the one worth testing end to end.
"""

from __future__ import annotations

import aiosqlite

from mira.storage.sqlite import SqliteRepository

_LEGACY_TABLE = """
    CREATE TABLE llm_usage (
        user_id               INTEGER NOT NULL REFERENCES users(id),
        date                  TEXT NOT NULL,
        model                 TEXT NOT NULL DEFAULT '',
        label                 TEXT NOT NULL DEFAULT '',
        input_tokens          INTEGER NOT NULL DEFAULT 0,
        output_tokens         INTEGER NOT NULL DEFAULT 0,
        cache_read_tokens     INTEGER NOT NULL DEFAULT 0,
        cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, date, model, label)
    )
"""


async def _legacy_db(tmp_path, rows: list[tuple]) -> str:
    db = tmp_path / "legacy.db"
    conn = await aiosqlite.connect(db)
    await conn.execute(
        "CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT NOT NULL,"
        " password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user',"
        " token_version INTEGER NOT NULL DEFAULT 0)"
    )
    await conn.execute(
        "INSERT INTO users (id, username, password_hash) VALUES (1, 'alice', 'x')"
    )
    await conn.execute(_LEGACY_TABLE)
    for row in rows:
        await conn.execute(
            "INSERT INTO llm_usage (user_id, date, model, label, input_tokens,"
            " output_tokens, cache_read_tokens, cache_creation_tokens)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            row,
        )
    await conn.commit()
    await conn.close()
    return str(db)


async def test_batch_column_is_added_and_existing_rows_preserved(tmp_path):
    db = await _legacy_db(
        tmp_path, [(1, "2026-08-10", "claude-sonnet-4-6", "student", 100, 50, 20, 10)]
    )
    repo = SqliteRepository(db)
    await repo.connect()
    try:
        async with repo._db.execute("PRAGMA table_info(llm_usage)") as cur:
            cols = {row[1] for row in await cur.fetchall()}
        assert "batch" in cols
        async with repo._db.execute(
            "SELECT user_id, date, model, label, batch, input_tokens, output_tokens,"
            " cache_read_tokens, cache_creation_tokens FROM llm_usage"
        ) as cur:
            rows = await cur.fetchall()
        # Everything recorded before batch tracking existed was a live call.
        assert rows == [(1, "2026-08-10", "claude-sonnet-4-6", "student", 0, 100, 50, 20, 10)]
    finally:
        await repo.close()


async def test_migrated_table_accepts_a_batch_row_alongside_its_live_twin(tmp_path):
    """The point of the rebuild: same key, different batch flag, two rows."""
    db = await _legacy_db(tmp_path, [(1, "2026-08-10", "m", "pipeline", 100, 50, 0, 0)])
    repo = SqliteRepository(db)
    await repo.connect()
    try:
        from mira.storage.usage_repository import UsageRepository

        usage = UsageRepository(repo._db)
        await usage.increment_usage(
            user_id=1, date="2026-08-10", model="m", input_tokens=7, output_tokens=3,
            label="pipeline", batch=True,
        )
        totals = {t.batch: t for t in await usage.totals_in_range(1, "2026-08-10", "2026-08-10")}
        assert totals[False].input_tokens == 100
        assert totals[True].input_tokens == 7
    finally:
        await repo.close()


async def test_migration_is_idempotent(tmp_path):
    db = await _legacy_db(tmp_path, [(1, "2026-08-10", "m", "student", 1, 2, 3, 4)])
    for _ in range(2):
        repo = SqliteRepository(db)
        await repo.connect()
        await repo.close()
    conn = await aiosqlite.connect(db)
    async with conn.execute("SELECT COUNT(*), SUM(input_tokens) FROM llm_usage") as cur:
        assert await cur.fetchall() == [(1, 1)]
    async with conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name LIKE 'llm_usage%'"
    ) as cur:
        # No stray rebuild table left behind.
        assert (await cur.fetchone())[0] == 1
    await conn.close()
