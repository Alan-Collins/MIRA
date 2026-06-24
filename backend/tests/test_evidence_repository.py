from __future__ import annotations

from pathlib import Path

import pytest

from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository
from .conftest import seed_users


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"))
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
        user_id=1,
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
        user_id=1,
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

    events = await evidence_repo.list_events(user_id=1, objective_id=objective.id)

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
            user_id=1,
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

    events = await evidence_repo.list_events(user_id=1, exercise_id=first.id)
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
        user_id=1,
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
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        current_status="partial",
        trend="improving",
        latest_evidence_event_id=event.id,
    )
    await evidence_repo.upsert_objective_state(
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        current_status="mastered",
        trend="stable",
        latest_evidence_event_id=event.id,
        mastered_at="2026-05-10T12:00:00+00:00",
    )

    state = await evidence_repo.get_objective_state(
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
    )

    assert state is not None
    assert state.current_status == "mastered"
    assert state.trend == "stable"
    assert state.mastered_at == "2026-05-10T12:00:00+00:00"


async def test_append_event_stores_criterion_id(
    evidence_repo: EvidenceRepository, course_repo: CourseRepository
) -> None:
    run = await course_repo.create_run(run_uid="run-crit", template_id=None, slug="crit", title="Crit")
    objective = await course_repo.create_objective(
        objective_uid="obj-crit",
        course_run_id=run.id,
        module_id=None,
        slug="recursion",
        label="Recursion",
    )
    criterion = await course_repo.create_criterion(
        objective.id, position=0, label="Identifies the base case"
    )

    event = await evidence_repo.append_event(
        event_uid="ev-crit",
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        criterion_id=criterion.id,
        exercise_id=None,
        conv_id="conv-1",
        session_id="session-1",
        status="mastered",
        evidence_kind="student_statement",
        evidence_excerpt="The base case stops the recursion.",
        interpretation="Named the base case.",
        confidence="high",
    )

    assert event.criterion_id == criterion.id
    fetched = await evidence_repo.get_event(event.id)
    assert fetched is not None and fetched.criterion_id == criterion.id

    # criterion_id is optional: objective-level (off-rubric) evidence omits it.
    objective_level = await evidence_repo.append_event(
        event_uid="ev-obj-level",
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id="conv-1",
        session_id="session-1",
        status="misconception",
        evidence_kind="student_statement",
        evidence_excerpt="Thinks recursion always loops forever.",
        interpretation="Off-rubric misconception.",
        confidence="medium",
    )
    assert objective_level.criterion_id is None


async def test_criterion_state_upsert_and_read(
    evidence_repo: EvidenceRepository, course_repo: CourseRepository
) -> None:
    run = await course_repo.create_run(run_uid="run-cs", template_id=None, slug="cs", title="CS")
    objective = await course_repo.create_objective(
        objective_uid="obj-cs",
        course_run_id=run.id,
        module_id=None,
        slug="loops",
        label="Loops",
    )
    crit_a = await course_repo.create_criterion(objective.id, position=0, label="A")
    crit_b = await course_repo.create_criterion(objective.id, position=1, label="B")

    await evidence_repo.upsert_criterion_state(
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        criterion_id=crit_a.id,
        current_status="partial",
        trend="improving",
        latest_evidence_event_id=None,
    )
    # Re-upsert promotes the same criterion (PK is user+run+criterion).
    await evidence_repo.upsert_criterion_state(
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        criterion_id=crit_a.id,
        current_status="mastered",
        trend="improving",
        latest_evidence_event_id=None,
        mastered_at="2026-05-10T12:00:00+00:00",
    )
    await evidence_repo.upsert_criterion_state(
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        criterion_id=crit_b.id,
        current_status="struggling",
        trend="worsening",
        latest_evidence_event_id=None,
    )

    state_a = await evidence_repo.get_criterion_state(
        user_id=1, course_run_id=run.id, criterion_id=crit_a.id
    )
    assert state_a is not None
    assert state_a.current_status == "mastered"
    assert state_a.mastered_at == "2026-05-10T12:00:00+00:00"

    states = await evidence_repo.list_criterion_states(user_id=1, course_run_id=run.id)
    assert {s.criterion_id: s.current_status for s in states} == {
        crit_a.id: "mastered",
        crit_b.id: "struggling",
    }

    for_objective = await evidence_repo.list_criterion_states(
        user_id=1, course_run_id=run.id, objective_id=objective.id
    )
    assert len(for_objective) == 2


async def test_learning_notes_create_filter_and_resolve(
    evidence_repo: EvidenceRepository, course_repo: CourseRepository
) -> None:
    run = await course_repo.create_run(run_uid="run-note", template_id=None, slug="note", title="Note")
    objective = await course_repo.create_objective(
        objective_uid="obj-note",
        course_run_id=run.id,
        module_id=None,
        slug="dicts",
        label="Dicts",
    )

    anchor = await evidence_repo.create_learning_note(
        note_uid="note-anchor",
        user_id=1,
        course_run_id=run.id,
        module_id=None,
        objective_id=None,
        criterion_id=None,
        kind="anchor",
        body="Knows Rust; respond well to ownership analogies.",
        evidence_excerpt="I've used Rust borrow-checking before.",
    )
    assert anchor.kind == "anchor"
    assert anchor.objective_id is None
    assert anchor.status == "active"

    await evidence_repo.create_learning_note(
        note_uid="note-misc",
        user_id=1,
        course_run_id=run.id,
        module_id=None,
        objective_id=objective.id,
        criterion_id=None,
        kind="misconception",
        body="Believes dict ordering is random.",
    )

    anchors = await evidence_repo.list_learning_notes(user_id=1, kind="anchor")
    assert [n.note_uid for n in anchors] == ["note-anchor"]

    active = await evidence_repo.list_learning_notes(user_id=1, status="active")
    assert {n.note_uid for n in active} == {"note-anchor", "note-misc"}

    await evidence_repo.update_learning_note_status("note-misc", status="resolved")
    still_active = await evidence_repo.list_learning_notes(user_id=1, status="active")
    assert [n.note_uid for n in still_active] == ["note-anchor"]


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
        user_id=1,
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
    assert fetched.user_id == 1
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
        user_id=1,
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
        user_id=1,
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
        user_id=1,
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


async def test_list_open_misconceptions_excludes_resolved(
    evidence_repo: EvidenceRepository, course_repo: CourseRepository
) -> None:
    run = await course_repo.create_run(run_uid="run-mc", template_id=None, slug="mc", title="MC")
    objective = await course_repo.create_objective(
        objective_uid="obj-rec",
        course_run_id=run.id,
        module_id=None,
        slug="recursion",
        label="Recursion",
    )

    open_mc = await evidence_repo.append_event(
        event_uid="mc-open",
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id="conv-1",
        session_id="s1",
        status="misconception",
        evidence_kind="student_statement",
        evidence_excerpt="Base case is optional.",
        interpretation="Thinks recursion needs no base case.",
        confidence="high",
    )
    resolved_mc = await evidence_repo.append_event(
        event_uid="mc-resolved",
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id="conv-1",
        session_id="s1",
        status="misconception",
        evidence_kind="student_statement",
        evidence_excerpt="Recursion is just a loop.",
        interpretation="Conflates recursion with iteration.",
        confidence="high",
    )
    resolution = await evidence_repo.append_event(
        event_uid="res-1",
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id="conv-2",
        session_id="s2",
        status="misconception_resolved",
        evidence_kind="student_statement",
        evidence_excerpt="Recursion calls itself with a smaller input until a base case.",
        interpretation="Now reasons correctly about recursion vs iteration.",
        confidence="high",
        resolves_event_uid="mc-resolved",
    )
    assert resolution.resolves_event_uid == "mc-resolved"

    open_mcs = await evidence_repo.list_open_misconceptions(user_id=1)
    assert [m.event_uid for m in open_mcs] == ["mc-open"]
    assert open_mc.resolves_event_uid is None
    assert resolved_mc.event_uid not in {m.event_uid for m in open_mcs}

    scoped = await evidence_repo.list_open_misconceptions(
        user_id=1, course_run_id=run.id, objective_id=objective.id
    )
    assert [m.event_uid for m in scoped] == ["mc-open"]


async def test_list_open_misconceptions_includes_free_floating(
    evidence_repo: EvidenceRepository, course_repo: CourseRepository
) -> None:
    run = await course_repo.create_run(run_uid="run-ff", template_id=None, slug="ff", title="FF")
    await evidence_repo.append_event(
        event_uid="mc-free",
        user_id=1,
        course_run_id=run.id,
        objective_id=None,
        exercise_id=None,
        conv_id="conv-1",
        session_id="s1",
        status="misconception",
        evidence_kind="student_statement",
        evidence_excerpt="Floats are exact.",
        interpretation="Off-rubric misconception not tied to an objective.",
        confidence="medium",
    )
    open_mcs = await evidence_repo.list_open_misconceptions(user_id=1)
    assert [m.event_uid for m in open_mcs] == ["mc-free"]
    assert open_mcs[0].objective_id is None
