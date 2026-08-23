"""Tests for ExerciseChangelogRepository."""

from __future__ import annotations

import pytest

from mira.storage.exercise_changelog_repository import ExerciseChangelogRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def repos(tmp_path):
    repo = SqliteRepository(tmp_path / "t.sqlite")
    await repo.connect()
    try:
        yield repo, ExerciseChangelogRepository(repo._conn)
    finally:
        await repo.close()


async def _exercise(repo: SqliteRepository, title: str = "Ex") -> int:
    ex = await ExerciseRepository(repo._conn).create(
        kind="pair_coding", title=title, description=None
    )
    return ex.id


async def test_add_and_list_returns_newest_first(repos):
    repo, log = repos
    ex_id = await _exercise(repo)
    await log.add(ex_id, severity="cosmetic", student_note="First")
    await log.add(ex_id, severity="breaking", student_note="Second")

    entries = await log.list_for_exercise(ex_id)
    assert [e.student_note for e in entries] == ["Second", "First"]


async def test_entries_are_scoped_to_their_exercise(repos):
    repo, log = repos
    a, b = await _exercise(repo, "A"), await _exercise(repo, "B")
    await log.add(a, severity="cosmetic", student_note="For A")

    assert await log.list_for_exercise(b) == []


async def test_add_records_topic_scope_and_reset_flag(repos):
    repo, log = repos
    ex_id = await _exercise(repo)
    entry = await log.add(
        ex_id,
        severity="breaking",
        topic_uid="tuples",
        sessions_reset=True,
        student_note="Rewritten",
        internal_note="Rubric was too narrow",
    )
    assert entry.topic_uid == "tuples"
    assert entry.sessions_reset is True
    assert entry.internal_note == "Rubric was too narrow"


async def test_student_visible_requires_a_note(repos):
    repo, log = repos
    ex_id = await _exercise(repo)
    silent = await log.add(ex_id, severity="silent", internal_note="Typo in my own notes")
    told = await log.add(ex_id, severity="cosmetic", student_note="Fixed a typo")

    assert silent.student_visible is False
    assert told.student_visible is True


async def test_redact_blanks_the_student_note_but_keeps_the_entry(repos):
    repo, log = repos
    ex_id = await _exercise(repo)
    entry = await log.add(
        ex_id, severity="divergent", student_note="The answer is 42", internal_note="oops"
    )

    redacted = await log.redact(entry.id)
    assert redacted is not None
    assert redacted.student_note == ""
    assert redacted.redacted_at is not None
    assert redacted.internal_note == "oops"
    assert redacted.student_visible is False
    assert len(await log.list_for_exercise(ex_id)) == 1


async def test_redact_is_idempotent_and_keeps_the_first_timestamp(repos):
    repo, log = repos
    ex_id = await _exercise(repo)
    entry = await log.add(ex_id, severity="divergent", student_note="Leak")

    first = await log.redact(entry.id)
    again = await log.redact(entry.id)
    assert first is not None and again is not None
    assert again.redacted_at == first.redacted_at


async def test_redact_returns_none_for_an_unknown_entry(repos):
    _, log = repos
    assert await log.redact(9999) is None


async def test_list_for_exercises_groups_by_exercise(repos):
    repo, log = repos
    a, b = await _exercise(repo, "A"), await _exercise(repo, "B")
    await log.add(a, severity="cosmetic", student_note="A1")
    await log.add(b, severity="cosmetic", student_note="B1")
    await log.add(a, severity="cosmetic", student_note="A2")

    grouped = await log.list_for_exercises([a, b])
    assert [e.student_note for e in grouped[a]] == ["A2", "A1"]
    assert [e.student_note for e in grouped[b]] == ["B1"]


async def test_list_for_exercises_with_no_ids_makes_no_query(repos):
    _, log = repos
    assert await log.list_for_exercises([]) == {}


async def test_delete_for_exercise_removes_every_entry(repos):
    repo, log = repos
    ex_id = await _exercise(repo)
    await log.add(ex_id, severity="cosmetic", student_note="One")
    await log.delete_for_exercise(ex_id)
    assert await log.list_for_exercise(ex_id) == []
