"""SharedExerciseRepository: pending shares consumed into mentor discussions."""

from __future__ import annotations

from pathlib import Path

import pytest

from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.shared_exercise_repository import SharedExerciseRepository
from mira.storage.sqlite import SqliteRepository
from .conftest import seed_users


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "t.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"), (2, "bob"))
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
async def exercise_repo(sqlite_repo: SqliteRepository) -> ExerciseRepository:
    return ExerciseRepository(sqlite_repo._conn)


@pytest.fixture
async def shared_repo(sqlite_repo: SqliteRepository) -> SharedExerciseRepository:
    return SharedExerciseRepository(sqlite_repo._conn)


async def test_record_share_and_list_pending_for_user(
    shared_repo: SharedExerciseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    exercise = await exercise_repo.create(kind="pair_coding", title="Pair Drill")

    row = await shared_repo.record_share(
        user_id=1,
        exercise_id=exercise.id,
        topic_uid=None,
        conv_id="pair-1",
    )

    pending = await shared_repo.list_pending_for_user(1)
    assert pending == [row]
    assert pending[0].exercise_id == exercise.id
    assert pending[0].conv_id == "pair-1"
    assert pending[0].consumed_at is None


async def test_pending_list_is_user_scoped_and_excludes_consumed(
    shared_repo: SharedExerciseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    exercise = await exercise_repo.create(kind="pair_coding", title="Pair Drill")
    alice = await shared_repo.record_share(
        user_id=1, exercise_id=exercise.id, topic_uid=None, conv_id=None
    )
    await shared_repo.record_share(
        user_id=2, exercise_id=exercise.id, topic_uid=None, conv_id=None
    )
    await shared_repo.consume_pending_for_user(1, "mentor-standalone-1")

    assert await shared_repo.list_pending_for_user(1) == []
    assert [row.user_id for row in await shared_repo.list_pending_for_user(2)] == [2]
    consumed = await shared_repo.get(alice.id)
    assert consumed is not None
    assert consumed.consumed_conv_id == "mentor-standalone-1"


async def test_consume_pending_marks_all_user_rows_atomically(
    shared_repo: SharedExerciseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    first = await exercise_repo.create(kind="pair_coding", title="One")
    second = await exercise_repo.create(kind="ta_office_hours", title="Two")
    await shared_repo.record_share(
        user_id=1, exercise_id=first.id, topic_uid=None, conv_id="pair-1"
    )
    await shared_repo.record_share(
        user_id=1, exercise_id=second.id, topic_uid="topic-a", conv_id="office-1"
    )

    consumed = await shared_repo.consume_pending_for_user(1, "mentor-standalone-1")

    assert [row.exercise_id for row in consumed] == [first.id, second.id]
    assert await shared_repo.list_pending_for_user(1) == []
    assert all(row.consumed_conv_id == "mentor-standalone-1" for row in consumed)


async def test_consume_share_consumes_only_that_row(
    shared_repo: SharedExerciseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    first = await exercise_repo.create(kind="pair_coding", title="One")
    second = await exercise_repo.create(kind="ta_office_hours", title="Two")
    a = await shared_repo.record_share(
        user_id=1, exercise_id=first.id, topic_uid=None, conv_id="pair-1"
    )
    b = await shared_repo.record_share(
        user_id=1, exercise_id=second.id, topic_uid="topic-a", conv_id="office-1"
    )

    consumed = await shared_repo.consume_share(a.id, 1, "mentor-standalone-1")

    assert consumed is not None
    assert consumed.id == a.id
    assert consumed.consumed_conv_id == "mentor-standalone-1"
    assert consumed.consumed_at is not None
    # Only the requested share is gone from the queue.
    remaining = await shared_repo.list_pending_for_user(1)
    assert [row.id for row in remaining] == [b.id]


async def test_consume_share_rejects_foreign_and_missing_and_repeat(
    shared_repo: SharedExerciseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    exercise = await exercise_repo.create(kind="pair_coding", title="One")
    alice_share = await shared_repo.record_share(
        user_id=1, exercise_id=exercise.id, topic_uid=None, conv_id=None
    )

    # Foreign user cannot consume it.
    assert await shared_repo.consume_share(alice_share.id, 2, "conv-x") is None
    # Unknown id.
    assert await shared_repo.consume_share(9999, 1, "conv-x") is None
    # First consume succeeds, a repeat is a no-op returning None.
    assert await shared_repo.consume_share(alice_share.id, 1, "conv-1") is not None
    assert await shared_repo.consume_share(alice_share.id, 1, "conv-2") is None
    # The original consume stands.
    stored = await shared_repo.get(alice_share.id)
    assert stored is not None and stored.consumed_conv_id == "conv-1"


async def test_exercise_delete_cascades_pending_rows(
    sqlite_repo: SqliteRepository,
    shared_repo: SharedExerciseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    exercise = await exercise_repo.create(kind="pair_coding", title="Pair Drill")
    await shared_repo.record_share(
        user_id=1, exercise_id=exercise.id, topic_uid=None, conv_id=None
    )

    await sqlite_repo._conn.execute("DELETE FROM exercises WHERE id = ?", (exercise.id,))
    await sqlite_repo._conn.commit()

    assert await shared_repo.list_pending_for_user(1) == []
