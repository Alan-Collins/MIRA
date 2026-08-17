"""UserExerciseStateRepository: per-user, per-exercise progress + archive state."""

from __future__ import annotations

from pathlib import Path

import aiosqlite
import pytest

from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository
from mira.storage.user_exercise_state_repository import (
    UserExerciseStateRepository,
)

from .conftest import seed_users


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, 1), (2, 2))
    try:
        yield r
    finally:
        await r.close()


@pytest.fixture
async def exercise_repo(sqlite_repo: SqliteRepository) -> ExerciseRepository:
    return ExerciseRepository(sqlite_repo._conn)


@pytest.fixture
async def state_repo(sqlite_repo: SqliteRepository) -> UserExerciseStateRepository:
    return UserExerciseStateRepository(sqlite_repo._conn)


async def _make_exercise(
    exercise_repo: ExerciseRepository,
    *,
    kind: str = "pair_coding",
    title: str = "Ex",
) -> int:
    ex = await exercise_repo.create(kind=kind, title=title)
    return ex.id


# ---------------------------------------------------------------------------
# get_state / set_status — parent row (topic_uid == '')
# ---------------------------------------------------------------------------


async def test_get_state_returns_none_when_no_row(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    assert await state_repo.get_state(1, ex_id) is None


async def test_set_status_inserts_parent_row(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_status(1, ex_id, status="in_progress")
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.user_id == 1
    assert state.exercise_id == ex_id
    assert state.topic_uid == ""
    assert state.status == "in_progress"
    assert state.archived_at is None
    assert state.pinned is False


async def test_new_row_defaults_review_flag_cleared_to_zero(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_status(1, ex_id, status="in_progress")
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.review_flag_cleared_event_id == 0


async def test_clear_review_flag_records_event_id_on_fresh_row(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.clear_review_flag(1, ex_id, event_id=42)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.review_flag_cleared_event_id == 42


async def test_clear_review_flag_is_monotonic(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.clear_review_flag(1, ex_id, event_id=42)
    # A later, smaller id must not lower the watermark.
    await state_repo.clear_review_flag(1, ex_id, event_id=10)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.review_flag_cleared_event_id == 42
    # A larger id advances it.
    await state_repo.clear_review_flag(1, ex_id, event_id=50)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.review_flag_cleared_event_id == 50


async def test_clear_review_flag_preserves_status_and_pinned(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_status(1, ex_id, status="finished")
    await state_repo.set_pinned(1, ex_id, pinned=True)
    await state_repo.clear_review_flag(1, ex_id, event_id=7)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.status == "finished"
    assert state.pinned is True
    assert state.review_flag_cleared_event_id == 7


async def test_set_status_updates_existing_row(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_status(1, ex_id, status="in_progress")
    await state_repo.set_status(1, ex_id, status="finished")
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.status == "finished"


async def test_set_status_preserves_archived_at_and_pinned(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.archive_for_user(1, ex_id)
    await state_repo.set_pinned(1, ex_id, pinned=True)
    pre = await state_repo.get_state(1, ex_id)
    assert pre is not None
    assert pre.archived_at is not None
    assert pre.pinned is True

    await state_repo.set_status(1, ex_id, status="finished")

    post = await state_repo.get_state(1, ex_id)
    assert post is not None
    assert post.status == "finished"
    assert post.archived_at == pre.archived_at
    assert post.pinned is True


async def test_set_status_preserves_display_title_and_manual_status(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_student_state(
        1, ex_id, display_title="Custom Name", manual_status="finished"
    )

    await state_repo.set_status(1, ex_id, status="in_progress")

    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.status == "in_progress"
    assert state.display_title == "Custom Name"
    assert state.manual_status == "finished"


async def test_set_status_rejects_invalid_status(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    with pytest.raises(aiosqlite.IntegrityError):
        await state_repo.set_status(1, ex_id, status=999)


# ---------------------------------------------------------------------------
# promote_to_in_progress — "you have been here", written when a session opens
#
# A promotion, never an assignment: opening a topic to re-read it must not undo
# the student's own Finished, and there is no per-topic manual_status column to
# protect it the way the parent row has one.
# ---------------------------------------------------------------------------


async def test_promote_to_in_progress_creates_the_row(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.promote_to_in_progress(1, ex_id)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.status == "in_progress"


async def test_promote_to_in_progress_lifts_a_not_started_row(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_status(1, ex_id, status="not_started")
    await state_repo.promote_to_in_progress(1, ex_id)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.status == "in_progress"


async def test_promote_to_in_progress_never_downgrades_finished(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo, kind="ta_office_hours", title="TA")
    await state_repo.set_status(1, ex_id, topic_uid="topic_a", status="finished")
    await state_repo.promote_to_in_progress(1, ex_id, topic_uid="topic_a")
    state = await state_repo.get_state(1, ex_id, topic_uid="topic_a")
    assert state is not None
    assert state.status == "finished"


async def test_promote_to_in_progress_preserves_pinned_and_archived(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.archive_for_user(1, ex_id)
    await state_repo.set_pinned(1, ex_id, pinned=True)
    await state_repo.promote_to_in_progress(1, ex_id)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.status == "in_progress"
    assert state.archived_at is not None
    assert state.pinned is True


async def test_promote_to_in_progress_only_touches_its_own_topic(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo, kind="ta_office_hours", title="TA")
    await state_repo.promote_to_in_progress(1, ex_id, topic_uid="topic_a")
    assert await state_repo.get_state(1, ex_id, topic_uid="topic_b") is None
    assert await state_repo.get_state(1, ex_id) is None


# ---------------------------------------------------------------------------
# Topic-level rows (topic_uid != '')
# ---------------------------------------------------------------------------


async def test_set_status_for_topic_row(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo, kind="ta_office_hours", title="TA")
    await state_repo.set_status(
        1, ex_id, topic_uid="topic_a", status="in_progress"
    )
    state = await state_repo.get_state(1, ex_id, topic_uid="topic_a")
    assert state is not None
    assert state.topic_uid == "topic_a"
    assert state.status == "in_progress"


async def test_topic_and_parent_rows_coexist(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo, kind="ta_office_hours", title="TA")
    await state_repo.set_status(1, ex_id, status="in_progress")
    await state_repo.set_status(
        1, ex_id, topic_uid="topic_a", status="finished"
    )
    parent = await state_repo.get_state(1, ex_id)
    topic = await state_repo.get_state(1, ex_id, topic_uid="topic_a")
    assert parent is not None and parent.topic_uid == ""
    assert topic is not None and topic.topic_uid == "topic_a"
    assert parent.status == "in_progress"
    assert topic.status == "finished"


async def test_two_topic_rows_do_not_collide(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo, kind="ta_office_hours", title="TA")
    await state_repo.set_status(
        1, ex_id, topic_uid="topic_a", status="in_progress"
    )
    await state_repo.set_status(
        1, ex_id, topic_uid="topic_b", status="finished"
    )
    assert (
        (await state_repo.get_state(1, ex_id, topic_uid="topic_a")).status
        == "in_progress"
    )
    assert (
        (await state_repo.get_state(1, ex_id, topic_uid="topic_b")).status
        == "finished"
    )


async def test_different_users_do_not_collide(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_status(1, ex_id, status="in_progress")
    await state_repo.set_status(2, ex_id, status="finished")
    assert (await state_repo.get_state(1, ex_id)).status == "in_progress"
    assert (await state_repo.get_state(2, ex_id)).status == "finished"


# ---------------------------------------------------------------------------
# archive_for_user / unarchive_for_user
# ---------------------------------------------------------------------------


async def test_archive_for_user_inserts_parent_row_when_missing(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.archive_for_user(1, ex_id)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.archived_at is not None
    # default status when archiving with no prior state
    assert state.status == "not_started"


async def test_archive_for_user_preserves_existing_status(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_status(1, ex_id, status="finished")
    await state_repo.archive_for_user(1, ex_id)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.status == "finished"
    assert state.archived_at is not None


async def test_unarchive_for_user_clears_archived_at(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.archive_for_user(1, ex_id)
    await state_repo.unarchive_for_user(1, ex_id)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.archived_at is None


async def test_unarchive_for_user_noop_when_no_row(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    # Should not raise; should not create a row.
    await state_repo.unarchive_for_user(1, ex_id)
    assert await state_repo.get_state(1, ex_id) is None


async def test_archive_only_affects_parent_row(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo, kind="ta_office_hours", title="TA")
    await state_repo.set_status(
        1, ex_id, topic_uid="topic_a", status="finished"
    )
    await state_repo.archive_for_user(1, ex_id)
    parent = await state_repo.get_state(1, ex_id)
    topic = await state_repo.get_state(1, ex_id, topic_uid="topic_a")
    assert parent is not None and parent.archived_at is not None
    assert topic is not None and topic.archived_at is None


# ---------------------------------------------------------------------------
# set_pinned
# ---------------------------------------------------------------------------


async def test_set_pinned_creates_parent_row_when_missing(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_pinned(1, ex_id, pinned=True)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.pinned is True
    assert state.status == "not_started"


async def test_set_pinned_toggles_off(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_pinned(1, ex_id, pinned=True)
    await state_repo.set_pinned(1, ex_id, pinned=False)
    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.pinned is False


# ---------------------------------------------------------------------------
# set_student_state
# ---------------------------------------------------------------------------


async def test_set_student_state_creates_parent_row_and_trims_title(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_student_state(
        1, ex_id, display_title="  Renamed Exercise  ", manual_status="finished"
    )

    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.status == "not_started"
    assert state.display_title == "Renamed Exercise"
    assert state.manual_status == "finished"


async def test_set_student_state_can_clear_display_title_and_manual_status(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_student_state(
        1, ex_id, display_title="Renamed", manual_status="in_progress"
    )
    await state_repo.set_student_state(
        1, ex_id, display_title=None, manual_status=None
    )

    state = await state_repo.get_state(1, ex_id)
    assert state is not None
    assert state.display_title is None
    assert state.manual_status is None


async def test_set_student_state_rejects_invalid_manual_status(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    with pytest.raises(aiosqlite.IntegrityError):
        await state_repo.set_student_state(1, ex_id, manual_status=999)


# ---------------------------------------------------------------------------
# list_states_for_exercise / list_for_user
# ---------------------------------------------------------------------------


async def test_list_states_for_exercise_returns_parent_and_topics(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo, kind="ta_office_hours", title="TA")
    await state_repo.set_status(1, ex_id, status="in_progress")
    await state_repo.set_status(
        1, ex_id, topic_uid="topic_a", status="finished"
    )
    await state_repo.set_status(
        1, ex_id, topic_uid="topic_b", status="in_progress"
    )
    rows = await state_repo.list_states_for_exercise(1, ex_id)
    uids = {r.topic_uid for r in rows}
    assert uids == {"", "topic_a", "topic_b"}


async def test_list_states_for_exercise_excludes_other_users(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo)
    await state_repo.set_status(1, ex_id, status="in_progress")
    await state_repo.set_status(2, ex_id, status="finished")
    rows = await state_repo.list_states_for_exercise(1, ex_id)
    assert len(rows) == 1
    assert rows[0].status == "in_progress"


async def test_list_for_user_returns_all_rows_for_user(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex1 = await _make_exercise(exercise_repo, title="Ex1")
    ex2 = await _make_exercise(exercise_repo, title="Ex2")
    await state_repo.set_status(1, ex1, status="in_progress")
    await state_repo.set_status(1, ex2, status="finished")
    await state_repo.set_status(2, ex1, status="in_progress")
    rows = await state_repo.list_for_user(1)
    assert {(r.exercise_id, r.status) for r in rows} == {
        (ex1, "in_progress"),
        (ex2, "finished"),
    }


# ---------------------------------------------------------------------------
# ON DELETE CASCADE
# ---------------------------------------------------------------------------


async def test_state_rows_cascade_on_exercise_delete(
    state_repo: UserExerciseStateRepository, exercise_repo: ExerciseRepository
):
    ex_id = await _make_exercise(exercise_repo, kind="ta_office_hours", title="TA")
    await state_repo.set_status(1, ex_id, status="in_progress")
    await state_repo.set_status(
        1, ex_id, topic_uid="topic_a", status="finished"
    )
    await state_repo.archive_for_user(1, ex_id)

    await exercise_repo.delete(ex_id)

    rows = await state_repo.list_states_for_exercise(1, ex_id)
    assert rows == []
