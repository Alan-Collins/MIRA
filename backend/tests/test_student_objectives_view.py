"""Tests for the student-facing objectives view: module grouping, newest-first
section ordering, can_test_out flag, time-gating, exclusion, and completion."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mira.learning.objectives_view import get_student_objectives_view
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository
from mira.storage.user_exercise_state_repository import UserExerciseStateRepository

from .conftest import seed_users

NOW = datetime(2026, 6, 14, 12, 0, tzinfo=timezone.utc)
USER = "1"


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "student-1"))
    try:
        yield repo
    finally:
        await repo.close()


async def _mark_completed(sqlite_repo: SqliteRepository, exercise_id: int) -> None:
    await sqlite_repo._conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (f"pair-{exercise_id}", "pair_coding", USER, exercise_id, NOW.isoformat()),
    )
    await sqlite_repo._conn.commit()


async def test_student_objectives_view_grouping_ordering_and_test_out_flag(
    sqlite_repo: SqliteRepository,
) -> None:
    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    evidence_repo = EvidenceRepository(sqlite_repo._conn)
    profile_repo = ProfileRepository(sqlite_repo._conn)

    run = await course_repo.create_run(
        run_uid="run-ov", template_id=None, slug="ov-run", title="Overview Run"
    )
    unit = await course_repo.create_section(
        section_uid="sec-unit", course_run_id=run.id, slug="unit-1", title="Unit 1",
    )
    week1 = await course_repo.create_module(
        module_uid="mod-1", course_run_id=run.id, section_id=unit.id,
        slug="week-01", title="Week 1",
        starts_at=(NOW - timedelta(days=10)).isoformat(),
    )
    week2 = await course_repo.create_module(
        module_uid="mod-2", course_run_id=run.id, section_id=unit.id,
        slug="week-02", title="Week 2",
        starts_at=(NOW - timedelta(days=3)).isoformat(),
    )
    future_module = await course_repo.create_module(
        module_uid="mod-future", course_run_id=run.id, section_id=unit.id,
        slug="week-09", title="Week 9",
        starts_at=(NOW + timedelta(days=10)).isoformat(),
    )

    # Week 1: a mastered objective (cannot test out).
    mastered = await course_repo.create_objective(
        objective_uid="obj-mastered", course_run_id=run.id, module_id=week1.id,
        slug="mastered", label="Mastered",
    )
    # Week 2: an untouched objective (can test out) with a targeting exercise.
    await course_repo.create_objective(
        objective_uid="obj-fresh", course_run_id=run.id, module_id=week2.id,
        slug="fresh", label="Fresh",
    )
    # Omitted: future module + excluded.
    await course_repo.create_objective(
        objective_uid="obj-future", course_run_id=run.id, module_id=future_module.id,
        slug="future-topic", label="Future",
    )
    excluded = await course_repo.create_objective(
        objective_uid="obj-excluded", course_run_id=run.id, module_id=week1.id,
        slug="excluded", label="Excluded",
    )
    await course_repo.update_objective(excluded.id, practice_excluded=True)

    fresh_ex = await exercise_repo.create(
        kind="pair_coding", title="Fresh Drill", course_run_id=run.id,
        objective_ids_json='["fresh"]', starter_code_language="python",
    )

    await evidence_repo.upsert_objective_state(
        user_id=USER, course_run_id=run.id, objective_id=mastered.id,
        current_status="mastered", trend="stable", latest_evidence_event_id=None,
    )

    result = await get_student_objectives_view(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        user_id=USER, course_run_slug="ov-run", at=NOW,
    )

    sections = result["sections"]
    # One section ("Unit 1"); its modules newest-available first; future omitted.
    assert [s["section"]["title"] for s in sections] == ["Unit 1"]
    module_groups = sections[0]["modules"]
    titles = [g["module"]["title"] for g in module_groups]
    assert titles == ["Week 2", "Week 1"]

    by_title = {g["module"]["title"]: g for g in module_groups}
    fresh = by_title["Week 2"]["objectives"][0]
    assert fresh["objective"]["slug"] == "fresh"
    assert fresh["objective_id"] > 0
    assert fresh["student_state"] == "untouched"
    assert fresh["can_test_out"] is True
    # Language derived from the (single) targeting exercise.
    assert fresh["language"] == "python"
    assert fresh["targeting_exercises"][0]["exercise_id"] == fresh_ex.id
    assert fresh["targeting_exercises"][0]["student_completed"] is False
    # Criteria are never exposed to students.
    assert "success_criteria" not in fresh["objective"]
    assert "mastery_criteria" not in fresh["objective"]

    mastered_entry = by_title["Week 1"]["objectives"][0]
    assert mastered_entry["student_state"] == "mastered"
    assert mastered_entry["can_test_out"] is False


async def test_student_objectives_view_includes_visible_criterion_breakdown(
    sqlite_repo: SqliteRepository,
) -> None:
    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    evidence_repo = EvidenceRepository(sqlite_repo._conn)
    profile_repo = ProfileRepository(sqlite_repo._conn)

    run = await course_repo.create_run(
        run_uid="run-crit", template_id=None, slug="crit-run", title="Crit Run"
    )
    obj = await course_repo.create_objective(
        objective_uid="obj-crit", course_run_id=run.id, module_id=None,
        slug="lists", label="Lists",
    )
    c1 = await course_repo.create_criterion(
        obj.id, position=0, label="Append"
    )
    await course_repo.create_criterion(
        obj.id, position=1, label="Slice"
    )
    formerly_hidden = await course_repo.create_criterion(
        obj.id, position=2, label="Third check",
    )
    await evidence_repo.upsert_criterion_state(
        user_id=USER, course_run_id=run.id, objective_id=obj.id, criterion_id=c1.id,
        current_status="mastered", trend="stable", latest_evidence_event_id=None,
    )
    await evidence_repo.upsert_criterion_state(
        user_id=USER, course_run_id=run.id, objective_id=obj.id,
        criterion_id=formerly_hidden.id,
        current_status="misconception", trend="declining", latest_evidence_event_id=None,
    )

    result = await get_student_objectives_view(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        user_id=USER, course_run_slug="crit-run", at=NOW,
    )

    entry = result["sections"][0]["modules"][0]["objectives"][0]
    criteria = entry["criteria"]
    # All criteria surface (the visible_to_persona feature was removed), ordered by position.
    assert [c["label"] for c in criteria] == ["Append", "Slice", "Third check"]
    states = {c["label"]: c["student_state"] for c in criteria}
    assert states == {
        "Append": "mastered", "Slice": "not_observed", "Third check": "misconception",
    }
    # The student view never exposes a criterion description field (the rubric text).
    assert all("description" not in c for c in criteria)


async def test_student_objectives_view_reports_progress_and_completion_per_exercise(
    sqlite_repo: SqliteRepository,
) -> None:
    """Each targeting exercise carries the same two signals its card shows.

    A session alone must never read as completed — that was the bug behind the
    old green tick in My Skills.
    """
    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    evidence_repo = EvidenceRepository(sqlite_repo._conn)
    profile_repo = ProfileRepository(sqlite_repo._conn)
    state_repo = UserExerciseStateRepository(sqlite_repo._conn)

    run = await course_repo.create_run(
        run_uid="run-comp", template_id=None, slug="comp-run", title="Completion Run"
    )
    obj = await course_repo.create_objective(
        objective_uid="obj-comp", course_run_id=run.id, module_id=None,
        slug="loops", label="Loops",
    )
    first = await course_repo.create_criterion(obj.id, position=0, label="Write a loop")
    await course_repo.create_criterion(obj.id, position=1, label="Trace a loop")

    started = await exercise_repo.create(
        kind="pair_coding", title="Loop Drill", course_run_id=run.id,
        objective_ids_json='["loops"]', starter_code_language="python",
    )
    untouched = await exercise_repo.create(
        kind="pair_coding", title="Loop Extra", course_run_id=run.id,
        objective_ids_json='["loops"]', starter_code_language="python",
    )

    # The student opened `started` and demonstrated one of its two targeted
    # criteria; they have never opened `untouched`.
    await _mark_completed(sqlite_repo, started.id)
    await state_repo.set_status(
        user_id=USER, exercise_id=started.id, topic_uid="", status="in_progress"
    )
    await evidence_repo.append_event(
        event_uid="ev-comp-1", user_id=USER, course_run_id=run.id, objective_id=obj.id,
        criterion_id=first.id, exercise_id=started.id, conv_id="pair-1", session_id="s1",
        status="partial", evidence_kind="objective_evidence", evidence_excerpt="x",
        interpretation="y", confidence="high",
    )

    result = await get_student_objectives_view(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        state_repo=state_repo,
        user_id=USER, course_run_slug="comp-run", at=NOW,
    )

    entry = result["sections"][0]["modules"][0]["objectives"][0]
    by_title = {t["title"]: t for t in entry["targeting_exercises"]}

    # Opened, one of two criteria met: in progress on both axes, never "finished".
    assert by_title["Loop Drill"]["state"] == "in_progress"
    assert by_title["Loop Drill"]["completion"] == {
        "state": "partial", "met_count": 1, "total_count": 2,
    }

    assert by_title["Loop Extra"]["state"] == "not_started"
    assert by_title["Loop Extra"]["completion"] == {
        "state": "none", "met_count": 0, "total_count": 2,
    }


async def test_student_objectives_view_without_state_repo_omits_progress(
    sqlite_repo: SqliteRepository,
) -> None:
    """The mentor's shared entry builder still works with no exercise-state repo."""
    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    run = await course_repo.create_run(
        run_uid="run-nostate", template_id=None, slug="nostate-run", title="No State"
    )
    await course_repo.create_objective(
        objective_uid="obj-nostate", course_run_id=run.id, module_id=None,
        slug="loops", label="Loops",
    )
    await exercise_repo.create(
        kind="pair_coding", title="Loop Drill", course_run_id=run.id,
        objective_ids_json='["loops"]',
    )

    result = await get_student_objectives_view(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=EvidenceRepository(sqlite_repo._conn),
        profile_repo=ProfileRepository(sqlite_repo._conn),
        user_id=USER, course_run_slug="nostate-run", at=NOW,
    )

    targeting = result["sections"][0]["modules"][0]["objectives"][0]["targeting_exercises"][0]
    assert targeting["state"] == "not_started"
    assert targeting["completion"]["state"] == "not_applicable"


async def test_student_objectives_view_unknown_run_returns_error(
    sqlite_repo: SqliteRepository,
) -> None:
    course_repo = CourseRepository(sqlite_repo._conn)
    result = await get_student_objectives_view(
        course_repo=course_repo,
        exercise_repo=ExerciseRepository(sqlite_repo._conn),
        evidence_repo=EvidenceRepository(sqlite_repo._conn),
        profile_repo=ProfileRepository(sqlite_repo._conn),
        user_id=USER, course_run_slug="nope", at=NOW,
    )
    assert result["error"] == "course_run_not_found"
