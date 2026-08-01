"""Tests for BatchJobRepository — the durable record of deferred LLM work.

Covers the lifecycle a job moves through (submitted → terminal → applied), the
open-jobs query the poller drives off, and the turnaround statistics the manager
stats element reports.
"""

from __future__ import annotations

import pathlib

import aiosqlite
import pytest

from mira.storage.batch_repository import BatchJobRepository

SCHEMA = pathlib.Path(__file__).resolve().parents[1] / "src/mira/storage/schema.sql"


@pytest.fixture
async def repo(tmp_path):
    conn = await aiosqlite.connect(tmp_path / "test.db")
    # Only the batch table is needed; pull it out of the real schema so the test
    # cannot drift from production DDL.
    sql = SCHEMA.read_text()
    start = sql.index("CREATE TABLE IF NOT EXISTS llm_batch_jobs")
    await conn.executescript(sql[start:])
    yield BatchJobRepository(conn)
    await conn.close()


async def test_create_and_fetch_by_batch_id(repo):
    await repo.create(
        batch_id="batch-1", provider="openai_responses", kind="session_summary",
        payload={"a": {"conv_id": "office_hours-1"}}, item_count=1,
    )
    job = await repo.get("batch-1")
    assert job.batch_id == "batch-1"
    assert job.status == "submitted"
    assert job.kind == "session_summary"
    assert job.payload == {"a": {"conv_id": "office_hours-1"}}
    assert job.item_count == 1
    assert job.submitted_at
    assert job.completed_at is None


async def test_get_returns_none_for_unknown_batch(repo):
    assert await repo.get("nope") is None


async def test_open_jobs_excludes_terminal_and_applied(repo):
    await repo.create(batch_id="open-1", provider="p", kind="k", payload={}, item_count=1)
    await repo.create(batch_id="open-2", provider="p", kind="k", payload={}, item_count=1)
    await repo.create(batch_id="done-1", provider="p", kind="k", payload={}, item_count=1)
    await repo.mark_terminal("done-1", status="completed")
    await repo.mark_applied("done-1")

    open_ids = {job.batch_id for job in await repo.open_jobs()}
    assert open_ids == {"open-1", "open-2"}


async def test_completed_but_unapplied_job_stays_open(repo):
    """Results have arrived but have not been written back yet — the poller must
    still see the job or the work is silently dropped."""
    await repo.create(batch_id="b-1", provider="p", kind="k", payload={}, item_count=1)
    await repo.mark_terminal("b-1", status="completed")
    assert {job.batch_id for job in await repo.open_jobs()} == {"b-1"}


async def test_mark_status_tracks_in_progress_without_completing(repo):
    await repo.create(batch_id="b-1", provider="p", kind="k", payload={}, item_count=1)
    await repo.mark_status("b-1", "in_progress")
    job = await repo.get("b-1")
    assert job.status == "in_progress"
    assert job.completed_at is None


async def test_mark_terminal_stamps_completed_at_once(repo):
    await repo.create(batch_id="b-1", provider="p", kind="k", payload={}, item_count=1)
    await repo.mark_terminal("b-1", status="completed")
    first = (await repo.get("b-1")).completed_at
    assert first is not None
    # A re-poll must not move the turnaround clock.
    await repo.mark_terminal("b-1", status="completed")
    assert (await repo.get("b-1")).completed_at == first


async def test_mark_terminal_records_failure_reason(repo):
    await repo.create(batch_id="b-1", provider="p", kind="k", payload={}, item_count=1)
    await repo.mark_terminal("b-1", status="failed", error="input file rejected")
    job = await repo.get("b-1")
    assert job.status == "failed"
    assert job.error == "input file rejected"


# ---------------------------------------------------------------------------
# Turnaround statistics (manager stats element)
# ---------------------------------------------------------------------------


async def _job_with_turnaround(repo, batch_id, kind, seconds):
    await repo.create(batch_id=batch_id, provider="p", kind=kind, payload={}, item_count=1)
    await repo._conn.execute(
        "UPDATE llm_batch_jobs SET submitted_at = ?, completed_at = ? WHERE batch_id = ?",
        ("2026-08-01T00:00:00+00:00",
         f"2026-08-01T00:{seconds // 60:02d}:{seconds % 60:02d}+00:00",
         batch_id),
    )
    await repo._conn.commit()


async def test_turnaround_stats_reports_median_p90_and_max(repo):
    for i, secs in enumerate([60, 120, 180, 240, 300, 360, 420, 480, 540, 3000]):
        await _job_with_turnaround(repo, f"b-{i}", "session_summary", secs)

    stats = await repo.turnaround_stats()
    row = stats["session_summary"]
    assert row["count"] == 10
    # Nearest-rank: median is the ceil(0.5*10) = 5th value, p90 the 9th.
    assert row["median_seconds"] == 300
    assert row["p90_seconds"] == 540
    # The lone 3000s outlier shows up as max but must not drag p90 with it.
    assert row["max_seconds"] == 3000


async def test_turnaround_stats_groups_by_kind(repo):
    await _job_with_turnaround(repo, "s-1", "session_summary", 60)
    await _job_with_turnaround(repo, "m-1", "module_review", 600)
    stats = await repo.turnaround_stats()
    assert stats["session_summary"]["max_seconds"] == 60
    assert stats["module_review"]["max_seconds"] == 600


async def test_turnaround_stats_ignores_incomplete_jobs(repo):
    await repo.create(batch_id="pending", provider="p", kind="session_summary",
                      payload={}, item_count=1)
    await _job_with_turnaround(repo, "done", "session_summary", 120)
    stats = await repo.turnaround_stats()
    assert stats["session_summary"]["count"] == 1


async def test_turnaround_stats_empty_when_nothing_completed(repo):
    assert await repo.turnaround_stats() == {}


async def test_turnaround_stats_single_job(repo):
    await _job_with_turnaround(repo, "b-1", "session_summary", 90)
    row = (await repo.turnaround_stats())["session_summary"]
    assert row == {"count": 1, "median_seconds": 90, "p90_seconds": 90, "max_seconds": 90}


async def test_pending_counts_by_kind(repo):
    """Drives the 'N sessions awaiting summarisation' UI signal."""
    await repo.create(batch_id="a", provider="p", kind="session_summary",
                      payload={"x": {}, "y": {}}, item_count=2)
    await repo.create(batch_id="b", provider="p", kind="session_summary",
                      payload={"z": {}}, item_count=1)
    await repo.create(batch_id="c", provider="p", kind="module_review",
                      payload={}, item_count=5)
    await repo.mark_terminal("b", status="completed")
    await repo.mark_applied("b")

    assert await repo.pending_item_counts() == {"session_summary": 2, "module_review": 5}


# ---------------------------------------------------------------------------
# Provider-side turnaround
# ---------------------------------------------------------------------------


async def test_turnaround_prefers_provider_timestamps(repo):
    """Our own completed_at is stamped when the poller *notices* a batch finished,
    so it carries up to one poll interval of detection lag. The provider's own
    timestamps are the real turnaround and must win when present."""
    await repo.create(batch_id="b-1", provider="p", kind="session_summary",
                      payload={}, item_count=1)
    # Local stamps say 10 minutes (submission + a late poll).
    await repo._conn.execute(
        "UPDATE llm_batch_jobs SET submitted_at = ?, completed_at = ? WHERE batch_id = ?",
        ("2026-08-01T00:00:00+00:00", "2026-08-01T00:10:00+00:00", "b-1"),
    )
    await repo._conn.commit()
    # The provider says it actually took 90 seconds.
    await repo.mark_terminal(
        "b-1", status="completed",
        provider_submitted_at=1754006400,          # 2026-08-01T00:00:00Z
        provider_completed_at=1754006400 + 90,
    )

    row = (await repo.turnaround_stats())["session_summary"]
    assert row["median_seconds"] == 90


async def test_turnaround_falls_back_to_local_stamps(repo):
    """A provider that reports no timestamps must still yield a figure."""
    await repo.create(batch_id="b-1", provider="p", kind="session_summary",
                      payload={}, item_count=1)
    await repo._conn.execute(
        "UPDATE llm_batch_jobs SET submitted_at = ?, completed_at = ? WHERE batch_id = ?",
        ("2026-08-01T00:00:00+00:00", "2026-08-01T00:05:00+00:00", "b-1"),
    )
    await repo._conn.commit()
    await repo.mark_terminal("b-1", status="completed")

    row = (await repo.turnaround_stats())["session_summary"]
    assert row["median_seconds"] == 300


async def test_provider_timestamps_stamped_once(repo):
    """Re-polling a terminal job must not move the turnaround clock."""
    await repo.create(batch_id="b-1", provider="p", kind="session_summary",
                      payload={}, item_count=1)
    await repo.mark_terminal("b-1", status="completed",
                             provider_submitted_at=1000, provider_completed_at=1120)
    await repo.mark_terminal("b-1", status="completed",
                             provider_submitted_at=1000, provider_completed_at=9999)
    row = (await repo.turnaround_stats())["session_summary"]
    assert row["median_seconds"] == 120


async def test_partial_provider_timestamps_fall_back(repo):
    """Only one half reported is not a usable span."""
    await repo.create(batch_id="b-1", provider="p", kind="session_summary",
                      payload={}, item_count=1)
    await repo._conn.execute(
        "UPDATE llm_batch_jobs SET submitted_at = ?, completed_at = ? WHERE batch_id = ?",
        ("2026-08-01T00:00:00+00:00", "2026-08-01T00:04:00+00:00", "b-1"),
    )
    await repo._conn.commit()
    await repo.mark_terminal("b-1", status="completed", provider_completed_at=1754006490)
    row = (await repo.turnaround_stats())["session_summary"]
    assert row["median_seconds"] == 240


async def test_missing_provider_columns_are_added_to_an_existing_table(tmp_path):
    """schema.sql uses CREATE TABLE IF NOT EXISTS, so a table an earlier run
    created never gains new columns on its own."""
    from mira.storage.sqlite import SqliteRepository

    db = tmp_path / "legacy.db"
    conn = await aiosqlite.connect(db)
    # The pre-provider-timestamps shape.
    await conn.execute(
        """CREATE TABLE llm_batch_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id TEXT NOT NULL UNIQUE, provider TEXT NOT NULL, kind TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'submitted', payload_json TEXT NOT NULL DEFAULT '{}',
            item_count INTEGER NOT NULL DEFAULT 0, error TEXT,
            submitted_at TEXT NOT NULL, completed_at TEXT, applied_at TEXT,
            created_at TEXT NOT NULL)"""
    )
    await conn.commit()
    await conn.close()

    repo = SqliteRepository(str(db))
    await repo.connect()
    try:
        async with repo._db.execute("PRAGMA table_info(llm_batch_jobs)") as cur:
            cols = {row[1] for row in await cur.fetchall()}
        assert "provider_submitted_at" in cols
        assert "provider_completed_at" in cols
    finally:
        await repo.close()

    # Reconnecting must not try to add them twice.
    repo2 = SqliteRepository(str(db))
    await repo2.connect()
    await repo2.close()
