"""Purging test-draft rows nobody came back for.

A draft is created by "Test exercise" and, now, by staging data files on an
exercise that has no id yet. Both are abandoned routinely — the manager closes
the tab, or cancels without the client reaching the delete. Nothing swept them
before, because a draft was a cheap invisible row; once it can hold up to the
per-exercise file budget on disk, "invisible and permanent" is the wrong
trade.
"""

from __future__ import annotations

import aiosqlite
import pytest

from mira.exercise.draft_cleanup import purge_abandoned_test_drafts
from mira.exercise.file_service import ExerciseFileStore
from mira.storage.exercise_file_repository import ExerciseFileRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SCHEMA_PATH


@pytest.fixture
async def conn(tmp_path):
    connection = await aiosqlite.connect(tmp_path / "test.db")
    await connection.executescript(SCHEMA_PATH.read_text())
    await connection.commit()
    yield connection
    await connection.close()


@pytest.fixture
def store(conn, tmp_path):
    return ExerciseFileStore(ExerciseFileRepository(conn), tmp_path / "files")


async def _draft(repo, conn, *, updated_at: str, source_id: int | None = None):
    ex = await repo.create(
        kind="pair_coding", title=f"Draft {updated_at}",
        is_test_draft=True, test_draft_source_id=source_id,
    )
    await conn.execute(
        "UPDATE exercises SET updated_at = ? WHERE id = ?", (updated_at, ex.id)
    )
    await conn.commit()
    return ex


async def test_an_old_untouched_draft_is_purged(conn, store):
    repo = ExerciseRepository(conn)
    draft = await _draft(repo, conn, updated_at="2020-01-01T00:00:00+00:00")
    await store.add(exercise_id=draft.id, filename="stale.csv", data=b"x")

    purged = await purge_abandoned_test_drafts(repo=repo, file_store=store, max_age_days=7)

    assert purged == 1
    assert await repo.get(draft.id) is None
    assert not store.dir_for(draft.id).exists()


async def test_a_recent_draft_is_left_alone(conn, store):
    """The manager may be mid-authoring in another tab, or between a test
    session and the save that adopts its files."""
    repo = ExerciseRepository(conn)
    from datetime import datetime, timezone
    draft = await _draft(repo, conn, updated_at=datetime.now(timezone.utc).isoformat())

    purged = await purge_abandoned_test_drafts(repo=repo, file_store=store, max_age_days=7)

    assert purged == 0
    assert await repo.get(draft.id) is not None


async def test_real_exercises_are_never_purged(conn, store):
    """However old and untouched — only `is_test_draft` rows are scratch."""
    repo = ExerciseRepository(conn)
    ex = await repo.create(kind="pair_coding", title="Real")
    await conn.execute(
        "UPDATE exercises SET updated_at = '2019-01-01T00:00:00+00:00' WHERE id = ?",
        (ex.id,),
    )
    await conn.commit()

    purged = await purge_abandoned_test_drafts(repo=repo, file_store=store, max_age_days=7)

    assert purged == 0
    assert await repo.get(ex.id) is not None


async def test_an_unparseable_timestamp_is_left_alone(conn, store):
    """Deleting on a timestamp we could not read would be the one unrecoverable
    outcome here, so an unreadable row is kept rather than swept."""
    repo = ExerciseRepository(conn)
    draft = await _draft(repo, conn, updated_at="not a date")

    purged = await purge_abandoned_test_drafts(repo=repo, file_store=store, max_age_days=7)

    assert purged == 0
    assert await repo.get(draft.id) is not None
