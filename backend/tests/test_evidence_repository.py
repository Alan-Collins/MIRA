from __future__ import annotations

from pathlib import Path

import pytest

from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def evidence_repo(sqlite_repo: SqliteRepository) -> EvidenceRepository:
    return EvidenceRepository(sqlite_repo._conn)


@pytest.fixture
def course_repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


async def test_evidence_events_are_append_only(
    evidence_repo: EvidenceRepository, course_repo: CourseRepository
) -> None:
    run = await course_repo.create_run(run_uid="run-ev", template_id=None, slug="ev", title="EV")
    objective = await course_repo.create_objective(
        objective_uid="obj-tuples",
        course_run_id=run.id,
        module_id=None,
        slug="tuples",
        label="Tuples",
    )

    first = await evidence_repo.append_event(
        event_uid="ev-1",
        user_id="alice",
        course_run_id=run.id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id="conv-1",
        session_id="session-1",
        status="partial",
        evidence_kind="student_statement",
        evidence_excerpt="Tuples are immutable.",
        interpretation="Student named immutability.",
        confidence="high",
        source_json={"turn": 3},
    )
    second = await evidence_repo.append_event(
        event_uid="ev-2",
        user_id="alice",
        course_run_id=run.id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id="conv-2",
        session_id="session-2",
        status="mastered",
        evidence_kind="code",
        evidence_excerpt="tuple_value[0] = 1 raises TypeError",
        interpretation="Student predicted tuple assignment failure.",
        confidence="medium",
        source_json={"turn": 5},
    )

    events = await evidence_repo.list_events(user_id="alice", objective_id=objective.id)

    assert [event.event_uid for event in events] == ["ev-1", "ev-2"]
    assert first.id != second.id
    with pytest.raises(ValueError, match="immutable"):
        await evidence_repo.update_event_status(first.id, "mastered")


async def test_list_events_filters_by_exercise_id(
    sqlite_repo: SqliteRepository,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run = await course_repo.create_run(run_uid="run-ex", template_id=None, slug="ex", title="EX")
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    first = await exercise_repo.create(kind="ta_office_hours", title="One")
    second = await exercise_repo.create(kind="ta_office_hours", title="Two")
    for uid, exercise_id in (("ev-a", first.id), ("ev-b", second.id), ("ev-c", first.id)):
        await evidence_repo.append_event(
            event_uid=uid,
            user_id="alice",
            course_run_id=run.id,
            objective_id=None,
            exercise_id=exercise_id,
            conv_id=f"conv-{uid}",
            session_id="session-1",
            status="partial",
            evidence_kind="student_statement",
            evidence_excerpt="x",
            interpretation="y",
            confidence="low",
        )

    events = await evidence_repo.list_events(user_id="alice", exercise_id=first.id)
    assert [event.event_uid for event in events] == ["ev-a", "ev-c"]


async def test_student_objective_state_upsert_and_read(
    evidence_repo: EvidenceRepository, course_repo: CourseRepository
) -> None:
    run = await course_repo.create_run(run_uid="run-state", template_id=None, slug="state", title="State")
    objective = await course_repo.create_objective(
        objective_uid="obj-state",
        course_run_id=run.id,
        module_id=None,
        slug="state",
        label="State",
    )
    event = await evidence_repo.append_event(
        event_uid="ev-state",
        user_id="alice",
        course_run_id=run.id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id=None,
        session_id=None,
        status="partial",
        evidence_kind="student_statement",
        evidence_excerpt="I can trace it.",
        interpretation="Partial understanding.",
        confidence="medium",
    )

    await evidence_repo.upsert_objective_state(
        user_id="alice",
        course_run_id=run.id,
        objective_id=objective.id,
        current_status="partial",
        trend="improving",
        latest_evidence_event_id=event.id,
    )
    await evidence_repo.upsert_objective_state(
        user_id="alice",
        course_run_id=run.id,
        objective_id=objective.id,
        current_status="mastered",
        trend="stable",
        latest_evidence_event_id=event.id,
        mastered_at="2026-05-10T12:00:00+00:00",
    )

    state = await evidence_repo.get_objective_state(
        user_id="alice",
        course_run_id=run.id,
        objective_id=objective.id,
    )

    assert state is not None
    assert state.current_status == "mastered"
    assert state.trend == "stable"
    assert state.mastered_at == "2026-05-10T12:00:00+00:00"


async def test_hidden_test_run_persistence(
    evidence_repo: EvidenceRepository, sqlite_repo: SqliteRepository
) -> None:
    exercise = await ExerciseRepository(sqlite_repo._conn).create(
        kind="pair_coding",
        title="Hidden test exercise",
    )
    run = await evidence_repo.create_hidden_test_run(
        run_uid="htr-1",
        conv_id="conv-1",
        exercise_id=exercise.id,
        user_id="alice",
        code_snapshot="print(add(1, 2))",
        test_code="assert add(1, 2) == 3",
        stdout="ok",
        stderr="",
        exit_code=0,
        status="passed",
    )

    fetched = await evidence_repo.get_hidden_test_run(run.id)

    assert fetched is not None
    assert fetched.run_uid == "htr-1"
    assert fetched.user_id == "alice"
    assert fetched.stdout == "ok"


async def test_list_hidden_test_runs_for_conversation(
    evidence_repo: EvidenceRepository, sqlite_repo: SqliteRepository
) -> None:
    exercise = await ExerciseRepository(sqlite_repo._conn).create(
        kind="pair_coding",
        title="Hidden test exercise",
    )
    await evidence_repo.create_hidden_test_run(
        run_uid="htr-1",
        conv_id="conv-1",
        exercise_id=exercise.id,
        user_id="alice",
        code_snapshot="print('first')",
        test_code="assert True",
        stdout="",
        stderr="",
        exit_code=0,
        status="passed",
    )
    await evidence_repo.create_hidden_test_run(
        run_uid="htr-2",
        conv_id="conv-2",
        exercise_id=exercise.id,
        user_id="alice",
        code_snapshot="print('other')",
        test_code="assert True",
        stdout="",
        stderr="",
        exit_code=0,
        status="passed",
    )
    await evidence_repo.create_hidden_test_run(
        run_uid="htr-3",
        conv_id="conv-1",
        exercise_id=exercise.id,
        user_id="alice",
        code_snapshot="print('second')",
        test_code="assert False",
        stdout="",
        stderr="failed",
        exit_code=1,
        status="failed",
    )

    runs = await evidence_repo.list_hidden_test_runs(conv_id="conv-1")

    assert [run.run_uid for run in runs] == ["htr-1", "htr-3"]
    assert runs[1].stderr == "failed"
