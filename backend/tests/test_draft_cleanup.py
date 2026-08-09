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
    # SQLite enforces foreign keys only when asked, and `SqliteRepository.connect`
    # asks. Without this the fixture cannot reproduce the constraint failures the
    # real database raises — which is exactly how a sweep that could not delete a
    # referenced draft passed its tests and then took application startup down.
    await connection.execute("PRAGMA foreign_keys = ON")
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


# ---------------------------------------------------------------------------
# Rows that point at the draft
# ---------------------------------------------------------------------------
#
# Two tables reference `exercises` *without* ON DELETE CASCADE, so a draft that
# has been test-run cannot simply be deleted. The manager test session that runs
# hidden tests writes `hidden_test_runs` against the draft's id, which is exactly
# what a real deployment accumulates — and what took the sweep, and with it the
# whole application startup, down with a FOREIGN KEY constraint failure.


async def test_a_draft_with_a_hidden_test_run_is_still_purged(conn, store):
    from mira.storage.evidence_repository import EvidenceRepository

    repo = ExerciseRepository(conn)
    draft = await _draft(repo, conn, updated_at="2020-01-01T00:00:00+00:00")
    await EvidenceRepository(conn).create_hidden_test_run(
        run_uid="htr-1", conv_id="pair-test", exercise_id=draft.id, user_id=None,
        code_snapshot="x = 1", test_code="assert x == 1", stdout="", stderr="",
        exit_code=0, status="passed",
    )

    purged = await purge_abandoned_test_drafts(repo=repo, file_store=store, max_age_days=7)

    assert purged == 1
    assert await repo.get(draft.id) is None
    async with conn.execute(
        "SELECT COUNT(*) FROM hidden_test_runs WHERE exercise_id = ?", (draft.id,)
    ) as cur:
        assert (await cur.fetchone())[0] == 0


async def test_a_draft_with_evidence_events_is_still_purged(conn, store):
    """Test runs are excluded from summarisation, so this is rarer — but the FK
    is identical and the failure mode is a dead application, not a stale row."""
    from mira.storage.evidence_repository import EvidenceRepository

    repo = ExerciseRepository(conn)
    draft = await _draft(repo, conn, updated_at="2020-01-01T00:00:00+00:00")
    await conn.execute(
        "INSERT INTO users (id, username, role, created_at)"
        " VALUES (1, 'student', 'user', '2020-01-01T00:00:00+00:00')"
    )
    await conn.commit()
    await EvidenceRepository(conn).append_event(
        event_uid="ev-1", user_id=1, course_run_id=None, objective_id=None,
        criterion_id=None, exercise_id=draft.id, conv_id="pair-test", session_id="s1",
        status="partial", evidence_kind="student_statement", evidence_excerpt="x",
        interpretation="y", confidence="high", source_json={},
    )

    purged = await purge_abandoned_test_drafts(repo=repo, file_store=store, max_age_days=7)

    assert purged == 1
    assert await repo.get(draft.id) is None
    # Detached, not destroyed: evidence is scored against objectives, which are
    # still there — deleting an exercise must not rewrite a student's history.
    async with conn.execute(
        "SELECT exercise_id FROM learning_evidence_events WHERE event_uid = 'ev-1'"
    ) as cur:
        assert (await cur.fetchone())[0] is None


async def test_one_undeletable_draft_cannot_stop_the_sweep_or_startup(conn, store):
    """The sweep runs inside the application lifespan. Whatever it meets, it must
    log and move on — a cleanup task is never worth refusing to start over."""
    repo = ExerciseRepository(conn)
    good = await _draft(repo, conn, updated_at="2020-01-01T00:00:00+00:00")

    class _Exploding:
        async def list_test_drafts(self):
            return await repo.list_test_drafts()

        async def delete(self, exercise_id: int):
            if exercise_id != good.id:
                raise RuntimeError("something else still references this row")
            await repo.delete(exercise_id)

    bad = await _draft(repo, conn, updated_at="2020-01-01T00:00:00+00:00")

    purged = await purge_abandoned_test_drafts(
        repo=_Exploding(), file_store=store, max_age_days=7,
    )

    assert purged == 1
    assert await repo.get(good.id) is None
    assert await repo.get(bad.id) is not None
