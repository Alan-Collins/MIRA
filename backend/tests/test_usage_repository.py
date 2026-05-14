"""Tests for UsageRepository — per-(user, date, model, label) accounting."""

from __future__ import annotations

import aiosqlite
import pytest

from mira.storage.sqlite import run_migrations
from mira.storage.usage_repository import UsageRepository


async def _make_conn(tmp_path):
    db_path = tmp_path / "test.db"
    conn = await aiosqlite.connect(db_path)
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
    """)
    await conn.commit()
    return conn


@pytest.mark.asyncio
async def test_increment_usage_writes_row_with_label(tmp_path):
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-03-01", model="claude-sonnet-4-6",
        input_tokens=100, output_tokens=50,
        cache_read_tokens=20, cache_creation_tokens=10,
        label="student",
    )
    async with conn.execute(
        "SELECT label, input_tokens, output_tokens, cache_read_tokens, cache_creation_tokens"
        " FROM llm_usage WHERE user_id = 1 AND date = '2025-03-01'"
    ) as cur:
        rows = await cur.fetchall()
    assert rows == [("student", 100, 50, 20, 10)]
    await conn.close()


@pytest.mark.asyncio
async def test_increment_usage_different_labels_create_separate_rows(tmp_path):
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-03-02", model="claude-sonnet-4-6",
        input_tokens=100, output_tokens=50, label="student",
    )
    await repo.increment_usage(
        user_id=1, date="2025-03-02", model="claude-sonnet-4-6",
        input_tokens=200, output_tokens=80, label="learning_evidence_extraction",
    )
    async with conn.execute(
        "SELECT label, input_tokens FROM llm_usage WHERE user_id = 1 AND date = '2025-03-02'"
        " ORDER BY label"
    ) as cur:
        rows = await cur.fetchall()
    assert rows == [("learning_evidence_extraction", 200), ("student", 100)]
    await conn.close()


@pytest.mark.asyncio
async def test_increment_usage_same_label_sums(tmp_path):
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-03-03", model="claude-sonnet-4-6",
        input_tokens=100, output_tokens=50, label="student",
    )
    await repo.increment_usage(
        user_id=1, date="2025-03-03", model="claude-sonnet-4-6",
        input_tokens=10, output_tokens=5,
        cache_read_tokens=2, cache_creation_tokens=1, label="student",
    )
    async with conn.execute(
        "SELECT input_tokens, output_tokens, cache_read_tokens, cache_creation_tokens"
        " FROM llm_usage WHERE user_id = 1 AND date = '2025-03-03' AND label = 'student'"
    ) as cur:
        rows = await cur.fetchall()
    assert rows == [(110, 55, 2, 1)]
    await conn.close()


@pytest.mark.asyncio
async def test_get_usage_sums_across_labels(tmp_path):
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-03-04", model="claude-sonnet-4-6",
        input_tokens=100, output_tokens=50, label="student",
    )
    await repo.increment_usage(
        user_id=1, date="2025-03-04", model="claude-sonnet-4-6",
        input_tokens=70, output_tokens=30, label="learning_evidence_extraction",
    )
    inp, out = await repo.get_usage(1, "2025-03-04")
    assert (inp, out) == (170, 80)
    await conn.close()


@pytest.mark.asyncio
async def test_increment_usage_default_label_is_empty_string(tmp_path):
    """Callers that don't pass a label keep working — row is stored under label=''."""
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-03-05", model="claude-sonnet-4-6",
        input_tokens=10, output_tokens=5,
    )
    async with conn.execute(
        "SELECT label, input_tokens FROM llm_usage"
        " WHERE user_id = 1 AND date = '2025-03-05'"
    ) as cur:
        rows = await cur.fetchall()
    assert rows == [("", 10)]
    await conn.close()


@pytest.mark.asyncio
async def test_get_effective_input_usage_returns_zero_when_no_rows(tmp_path):
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    effective, out = await repo.get_effective_input_usage(1, "2025-04-01")
    assert (effective, out) == (0, 0)
    await conn.close()


@pytest.mark.asyncio
async def test_get_effective_input_usage_pure_base_input(tmp_path):
    """Rows with only base input/output are reflected directly."""
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-04-02", model="claude-sonnet-4-6",
        input_tokens=100, output_tokens=50,
    )
    effective, out = await repo.get_effective_input_usage(1, "2025-04-02")
    assert (effective, out) == (100, 50)
    await conn.close()


@pytest.mark.asyncio
async def test_get_effective_input_usage_applies_cache_read_weight(tmp_path):
    """cache_read_tokens default weight is 0.10 (Sonnet $0.30/$3.00)."""
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-04-03", model="claude-sonnet-4-6",
        input_tokens=0, output_tokens=0,
        cache_read_tokens=2000, cache_creation_tokens=0,
    )
    effective, _ = await repo.get_effective_input_usage(1, "2025-04-03")
    # 2000 * 0.10 = 200
    assert effective == 200
    await conn.close()


@pytest.mark.asyncio
async def test_get_effective_input_usage_applies_cache_creation_weight(tmp_path):
    """cache_creation_tokens default weight is 1.25 (Sonnet $3.75/$3.00)."""
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-04-04", model="claude-sonnet-4-6",
        input_tokens=0, output_tokens=0,
        cache_read_tokens=0, cache_creation_tokens=400,
    )
    effective, _ = await repo.get_effective_input_usage(1, "2025-04-04")
    # 400 * 1.25 = 500
    assert effective == 500
    await conn.close()


@pytest.mark.asyncio
async def test_get_effective_input_usage_combines_all_token_types(tmp_path):
    """Effective input sums base + weighted(cache_creation) + weighted(cache_read)."""
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-04-05", model="claude-sonnet-4-6",
        input_tokens=100, output_tokens=40,
        cache_read_tokens=2000, cache_creation_tokens=400,
    )
    effective, out = await repo.get_effective_input_usage(1, "2025-04-05")
    # 100 + 2000*0.10 + 400*1.25 = 100 + 200 + 500 = 800
    assert (effective, out) == (800, 40)
    await conn.close()


@pytest.mark.asyncio
async def test_get_effective_input_usage_sums_across_rows(tmp_path):
    """Multiple rows (different labels) for the same (user, date) sum correctly."""
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-04-06", model="claude-sonnet-4-6",
        input_tokens=50, output_tokens=20,
        cache_read_tokens=1000, cache_creation_tokens=100, label="student",
    )
    await repo.increment_usage(
        user_id=1, date="2025-04-06", model="claude-sonnet-4-6",
        input_tokens=50, output_tokens=20,
        cache_read_tokens=1000, cache_creation_tokens=300, label="learning_evidence_extraction",
    )
    effective, out = await repo.get_effective_input_usage(1, "2025-04-06")
    # base 100 + cache_read 2000*0.10=200 + cache_creation 400*1.25=500 = 800; output 40
    assert (effective, out) == (800, 40)
    await conn.close()


@pytest.mark.asyncio
async def test_get_effective_input_usage_custom_weights(tmp_path):
    """Caller can override the default weights."""
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-04-07", model="claude-sonnet-4-6",
        input_tokens=0, output_tokens=0,
        cache_read_tokens=1000, cache_creation_tokens=1000,
    )
    # Set both weights to zero: cache should not contribute at all.
    effective, _ = await repo.get_effective_input_usage(
        1, "2025-04-07",
        cache_read_weight=0.0, cache_creation_weight=0.0,
    )
    assert effective == 0
    await conn.close()


@pytest.mark.asyncio
async def test_get_usage_unchanged_by_cache_columns(tmp_path):
    """Raw get_usage continues to return only base input/output sums."""
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-04-08", model="claude-sonnet-4-6",
        input_tokens=100, output_tokens=50,
        cache_read_tokens=10000, cache_creation_tokens=10000,
    )
    inp, out = await repo.get_usage(1, "2025-04-08")
    assert (inp, out) == (100, 50)
    await conn.close()


@pytest.mark.asyncio
async def test_increment_usage_through_full_migrations(tmp_path):
    """Smoke: after run_migrations on a fresh DB shape, increment_usage with label works end-to-end."""
    db_path = tmp_path / "test.db"
    async with aiosqlite.connect(db_path) as conn:
        # Start from the pre-label schema and let run_migrations bring it forward.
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
        await run_migrations(conn)

        repo = UsageRepository(conn)
        await repo.increment_usage(
            user_id=1, date="2025-04-01", model="claude-sonnet-4-6",
            input_tokens=42, output_tokens=7, label="auto_title",
        )
        async with conn.execute(
            "SELECT label, input_tokens, output_tokens FROM llm_usage"
            " WHERE user_id = 1 AND date = '2025-04-01'"
        ) as cur:
            rows = await cur.fetchall()
        assert rows == [("auto_title", 42, 7)]
