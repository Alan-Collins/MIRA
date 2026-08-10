"""Deleting a mastery criterion: its evidence, its ledger row, and the roll-up.

A criterion a manager decides not to assess has to disappear completely. Left
half-deleted it is worse than useless: the FK on ``learning_evidence_events`` blocks
the delete outright, and a criterion state the student can never move keeps its
objective pinned below mastery forever.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import seed_users
from mira.learning.state_service import LearningStateService
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"), (2, "bob"))
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def course_repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


@pytest.fixture
def evidence_repo(sqlite_repo: SqliteRepository) -> EvidenceRepository:
    return EvidenceRepository(sqlite_repo._conn)


@pytest.fixture
def service(evidence_repo, course_repo) -> LearningStateService:
    return LearningStateService(evidence_repo=evidence_repo, course_repo=course_repo)


async def _seed(course_repo: CourseRepository, *labels: str):
    run = await course_repo.create_run(
        run_uid="run-1", template_id=None, slug="cs1", title="CS1"
    )
    objective = await course_repo.create_objective(
        objective_uid="obj-1", course_run_id=run.id, module_id=None,
        slug="branching", label="Branching",
    )
    criteria = [
        await course_repo.create_criterion(objective.id, position=i, label=label)
        for i, label in enumerate(labels)
    ]
    return run, objective, criteria


async def _event(
    repo: EvidenceRepository,
    *,
    uid: str,
    run_id: int,
    objective_id: int,
    criterion_id: int | None,
    status: str,
    user_id: str = "1",
    resolves_event_uid: str | None = None,
):
    return await repo.append_event(
        event_uid=uid,
        user_id=user_id,
        course_run_id=run_id,
        objective_id=objective_id,
        criterion_id=criterion_id,
        exercise_id=None,
        conv_id=f"conv-{uid}",
        session_id=f"session-{uid}",
        status=status,
        evidence_kind="student_statement",
        evidence_excerpt=f"evidence {status}",
        interpretation=f"interpreted as {status}",
        confidence="high",
        resolves_event_uid=resolves_event_uid,
    )


async def test_delete_criterion_purges_its_evidence(course_repo, evidence_repo) -> None:
    """The FK on learning_evidence_events has no ON DELETE, so without purging the
    delete raises IntegrityError and the request 500s mid-loop."""
    run, objective, (keep, drop) = await _seed(course_repo, "Writes an if", "Writes elif")
    await _event(evidence_repo, uid="e-keep", run_id=run.id, objective_id=objective.id,
                 criterion_id=keep.id, status="mastered")
    await _event(evidence_repo, uid="e-drop", run_id=run.id, objective_id=objective.id,
                 criterion_id=drop.id, status="partial")

    await course_repo.delete_criterion(drop.id)

    remaining = await evidence_repo.list_events(user_id="1")
    assert [e.event_uid for e in remaining] == ["e-keep"]
    assert [c.id for c in await course_repo.list_criteria_for_objective(objective.id)] == [keep.id]


async def test_delete_criterion_leaves_other_criteria_evidence_alone(
    course_repo, evidence_repo
) -> None:
    run, objective, (a, b, c) = await _seed(course_repo, "A", "B", "C")
    for crit, uid in ((a, "e-a"), (b, "e-b"), (c, "e-c")):
        await _event(evidence_repo, uid=uid, run_id=run.id, objective_id=objective.id,
                     criterion_id=crit.id, status="mastered")

    await course_repo.delete_criterion(b.id)

    assert sorted(e.event_uid for e in await evidence_repo.list_events(user_id="1")) == [
        "e-a", "e-c"
    ]


async def test_delete_criterion_drops_only_its_own_ledger_row(
    course_repo, evidence_repo, service
) -> None:
    run, objective, (keep, drop) = await _seed(course_repo, "Keep", "Drop")
    await _event(evidence_repo, uid="e-keep", run_id=run.id, objective_id=objective.id,
                 criterion_id=keep.id, status="mastered")
    await _event(evidence_repo, uid="e-drop", run_id=run.id, objective_id=objective.id,
                 criterion_id=drop.id, status="partial")
    await service.derive_for_student(user_id="1", course_run_id=run.id)
    assert len(await evidence_repo.list_criterion_states(
        user_id="1", course_run_id=run.id)) == 2

    await course_repo.delete_criterion(drop.id)

    states = await evidence_repo.list_criterion_states(user_id="1", course_run_id=run.id)
    assert [s.criterion_id for s in states] == [keep.id]


async def test_resettle_promotes_an_objective_the_deleted_criterion_was_holding_back(
    course_repo, evidence_repo, service
) -> None:
    """The point of the whole exercise: a criterion stuck at partial kept the objective
    off mastery, and the manager has now decided it should never have been assessed."""
    run, objective, (mastered, blocker) = await _seed(course_repo, "Mastered", "Blocker")
    await _event(evidence_repo, uid="e-m", run_id=run.id, objective_id=objective.id,
                 criterion_id=mastered.id, status="mastered")
    await _event(evidence_repo, uid="e-b", run_id=run.id, objective_id=objective.id,
                 criterion_id=blocker.id, status="partial")
    await service.derive_for_student(user_id="1", course_run_id=run.id)
    before = await evidence_repo.get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id)
    assert before.current_status == "partial"

    await course_repo.delete_criterion(blocker.id)
    await service.resettle_objective(
        user_id="1", course_run_id=run.id, objective_id=objective.id)

    after = await evidence_repo.get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id)
    assert after.current_status == "mastered"


async def test_resettle_clears_the_state_row_when_no_evidence_survives(
    course_repo, evidence_repo, service
) -> None:
    """Otherwise the student keeps seeing a status derived entirely from a criterion
    that no longer exists, and nothing will ever recompute it."""
    run, objective, (only,) = await _seed(course_repo, "Only")
    await _event(evidence_repo, uid="e-1", run_id=run.id, objective_id=objective.id,
                 criterion_id=only.id, status="partial")
    await service.derive_for_student(user_id="1", course_run_id=run.id)
    assert await evidence_repo.get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id) is not None

    # Deleting the objective's last criterion is impossible through the API, so seed a
    # second one to delete the evidenced criterion legitimately.
    await course_repo.create_criterion(objective.id, position=1, label="Replacement")
    await course_repo.delete_criterion(only.id)
    await service.resettle_objective(
        user_id="1", course_run_id=run.id, objective_id=objective.id)

    assert await evidence_repo.get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id) is None


async def test_deleting_a_criterion_clears_a_misconception_that_pinned_the_objective(
    course_repo, evidence_repo, service
) -> None:
    """An open misconception forces the objective to `misconception` and only an
    explicit resolution clears it — so one tagged to a deleted criterion would pin the
    objective below mastery permanently."""
    run, objective, (mastered, doomed) = await _seed(course_repo, "Mastered", "Doomed")
    await _event(evidence_repo, uid="e-m", run_id=run.id, objective_id=objective.id,
                 criterion_id=mastered.id, status="mastered")
    await _event(evidence_repo, uid="e-mis", run_id=run.id, objective_id=objective.id,
                 criterion_id=doomed.id, status="misconception")
    await service.derive_for_student(user_id="1", course_run_id=run.id)
    before = await evidence_repo.get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id)
    assert before.current_status == "misconception"

    await course_repo.delete_criterion(doomed.id)
    await service.resettle_objective(
        user_id="1", course_run_id=run.id, objective_id=objective.id)

    after = await evidence_repo.get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id)
    assert after.current_status == "mastered"


async def test_purge_takes_a_resolution_with_its_misconception(
    course_repo, evidence_repo
) -> None:
    """A resolution copies the criterion_id of the misconception it resolves, so both
    sides of a pair are always tagged alike — purging by criterion can never strand a
    resolution and silently re-open a misconception elsewhere."""
    run, objective, (keep, drop) = await _seed(course_repo, "Keep", "Drop")
    mis = await _event(evidence_repo, uid="e-mis", run_id=run.id,
                       objective_id=objective.id, criterion_id=drop.id,
                       status="misconception")
    await _event(evidence_repo, uid="e-res", run_id=run.id, objective_id=objective.id,
                 criterion_id=drop.id, status="misconception_resolved",
                 resolves_event_uid=mis.event_uid)
    await _event(evidence_repo, uid="e-keep", run_id=run.id, objective_id=objective.id,
                 criterion_id=keep.id, status="mastered")

    await course_repo.delete_criterion(drop.id)

    assert [e.event_uid for e in await evidence_repo.list_events(user_id="1")] == ["e-keep"]


async def test_user_ids_with_criterion_evidence_finds_every_affected_student(
    course_repo, evidence_repo
) -> None:
    run, objective, (a, b) = await _seed(course_repo, "A", "B")
    await _event(evidence_repo, uid="e-1", run_id=run.id, objective_id=objective.id,
                 criterion_id=a.id, status="mastered", user_id="1")
    await _event(evidence_repo, uid="e-2", run_id=run.id, objective_id=objective.id,
                 criterion_id=a.id, status="partial", user_id="2")
    await _event(evidence_repo, uid="e-3", run_id=run.id, objective_id=objective.id,
                 criterion_id=b.id, status="mastered", user_id="2")

    assert sorted(await course_repo.user_ids_with_criterion_evidence([a.id])) == ["1", "2"]
    assert await course_repo.user_ids_with_criterion_evidence([b.id]) == ["2"]
    assert await course_repo.user_ids_with_criterion_evidence([]) == []
