"""Tests for UsageRepository — per-(user, date, model, label, batch) accounting."""

from __future__ import annotations

import aiosqlite
import pytest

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
            batch                 INTEGER NOT NULL DEFAULT 0,
            input_tokens          INTEGER NOT NULL DEFAULT 0,
            output_tokens         INTEGER NOT NULL DEFAULT 0,
            cache_read_tokens     INTEGER NOT NULL DEFAULT 0,
            cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, date, model, label, batch)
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
        "SELECT label, batch, input_tokens, output_tokens, cache_read_tokens,"
        " cache_creation_tokens FROM llm_usage WHERE user_id = 1 AND date = '2025-03-01'"
    ) as cur:
        rows = await cur.fetchall()
    assert rows == [("student", 0, 100, 50, 20, 10)]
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
async def test_batch_usage_is_kept_apart_from_standard_usage(tmp_path):
    """Batch tokens bill at their own rates, so they cannot share a row."""
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-03-06", model="gpt-5.6-terra",
        input_tokens=100, output_tokens=50, label="learning_evidence_extraction",
    )
    await repo.increment_usage(
        user_id=1, date="2025-03-06", model="gpt-5.6-terra",
        input_tokens=300, output_tokens=90, label="learning_evidence_extraction",
        batch=True,
    )
    async with conn.execute(
        "SELECT batch, input_tokens, output_tokens FROM llm_usage"
        " WHERE user_id = 1 AND date = '2025-03-06' ORDER BY batch"
    ) as cur:
        rows = await cur.fetchall()
    assert rows == [(0, 100, 50), (1, 300, 90)]
    await conn.close()


@pytest.mark.asyncio
async def test_batch_rows_of_the_same_label_sum_together(tmp_path):
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    for _ in range(2):
        await repo.increment_usage(
            user_id=1, date="2025-03-07", model="gpt-5.6-terra",
            input_tokens=10, output_tokens=5, label="x", batch=True,
        )
    async with conn.execute(
        "SELECT COUNT(*), SUM(input_tokens) FROM llm_usage WHERE date = '2025-03-07'"
    ) as cur:
        rows = await cur.fetchall()
    assert rows == [(1, 20)]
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


# --- totals_in_range -------------------------------------------------------


@pytest.mark.asyncio
async def test_totals_in_range_is_empty_with_no_rows(tmp_path):
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    assert await repo.totals_in_range(1, "2025-04-01", "2025-04-07") == []
    await conn.close()


@pytest.mark.asyncio
async def test_totals_in_range_sums_the_whole_window_per_batch_flag(tmp_path):
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    await repo.increment_usage(
        user_id=1, date="2025-04-01", model="m", input_tokens=100, output_tokens=10,
        cache_read_tokens=1000, cache_creation_tokens=20, label="student",
    )
    await repo.increment_usage(
        user_id=1, date="2025-04-03", model="m", input_tokens=50, output_tokens=5,
        label="mentor",
    )
    await repo.increment_usage(
        user_id=1, date="2025-04-03", model="m", input_tokens=7, output_tokens=3,
        label="learning_evidence_extraction", batch=True,
    )
    totals = {t.batch: t for t in await repo.totals_in_range(1, "2025-04-01", "2025-04-07")}
    assert totals[False].input_tokens == 150
    assert totals[False].output_tokens == 15
    assert totals[False].cache_read_tokens == 1000
    assert totals[False].cache_creation_tokens == 20
    assert (totals[True].input_tokens, totals[True].output_tokens) == (7, 3)
    await conn.close()


@pytest.mark.asyncio
async def test_totals_in_range_excludes_dates_outside_the_window(tmp_path):
    conn = await _make_conn(tmp_path)
    repo = UsageRepository(conn)
    for date in ("2025-04-06", "2025-04-07", "2025-04-14"):
        await repo.increment_usage(
            user_id=1, date=date, model="m", input_tokens=100, output_tokens=0,
        )
    totals = await repo.totals_in_range(1, "2025-04-07", "2025-04-13")
    assert [t.input_tokens for t in totals] == [100]
    await conn.close()


@pytest.mark.asyncio
async def test_totals_in_range_is_scoped_to_one_user(tmp_path):
    conn = await _make_conn(tmp_path)
    await conn.execute(
        "INSERT INTO users (id, username, password_hash, role) VALUES (2, 'bob', 'x', 'user')"
    )
    repo = UsageRepository(conn)
    await repo.increment_usage(user_id=1, date="2025-05-01", model="m", input_tokens=10, output_tokens=0)
    await repo.increment_usage(user_id=2, date="2025-05-01", model="m", input_tokens=99, output_tokens=0)
    totals = await repo.totals_in_range(1, "2025-05-01", "2025-05-01")
    assert [t.input_tokens for t in totals] == [10]
    await conn.close()
