from __future__ import annotations

from pathlib import Path

import pytest

from mira.learning.state_service import LearningStateService
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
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
def course_repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


@pytest.fixture
def evidence_repo(sqlite_repo: SqliteRepository) -> EvidenceRepository:
    return EvidenceRepository(sqlite_repo._conn)


@pytest.fixture
def service(
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> LearningStateService:
    return LearningStateService(evidence_repo=evidence_repo, course_repo=course_repo)


async def _seed_objective(course_repo: CourseRepository, slug: str = "tuples"):
    run = await course_repo.create_run(
        run_uid=f"run-{slug}",
        template_id=None,
        slug=f"cs1-{slug}",
        title="CS1",
    )
    objective = await course_repo.create_objective(
        objective_uid=f"obj-{slug}",
        course_run_id=run.id,
        module_id=None,
        slug=slug,
        label=f"{slug.title()} Objective",
    )
    return run, objective


async def _event(
    repo: EvidenceRepository,
    *,
    uid: str,
    user_id: str,
    run_id: int,
    objective_id: int,
    status: str,
):
    return await repo.append_event(
        event_uid=uid,
        user_id=user_id,
        course_run_id=run_id,
        objective_id=objective_id,
        exercise_id=None,
        conv_id=f"conv-{uid}",
        session_id=f"session-{uid}",
        status=status,
        evidence_kind="student_statement",
        evidence_excerpt=f"evidence {status}",
        interpretation=f"interpreted as {status}",
        confidence="high",
    )


async def test_derivation_improves_from_struggling_to_mastered(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, objective = await _seed_objective(course_repo)
    await _event(evidence_repo, uid="ev-1", user_id="alice", run_id=run.id, objective_id=objective.id, status="struggling")
    mastered = await _event(evidence_repo, uid="ev-2", user_id="alice", run_id=run.id, objective_id=objective.id, status="mastered")

    states = await service.derive_for_student(user_id="alice")

    assert len(states) == 1
    assert states[0].current_status == "mastered"
    assert states[0].trend == "improving"
    assert states[0].latest_evidence_event_id == mastered.id
    assert states[0].mastered_at == mastered.created_at


async def test_regression_only_occurs_after_prior_mastery(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, objective = await _seed_objective(course_repo)
    struggling = await _event(evidence_repo, uid="ev-1", user_id="alice", run_id=run.id, objective_id=objective.id, status="struggling")

    states = await service.derive_for_student(user_id="alice")

    assert states[0].current_status == "struggling"
    assert states[0].trend == "improving"
    assert states[0].latest_evidence_event_id == struggling.id
    assert states[0].regressed_at is None

    mastered = await _event(evidence_repo, uid="ev-2", user_id="alice", run_id=run.id, objective_id=objective.id, status="mastered")
    misconception = await _event(evidence_repo, uid="ev-3", user_id="alice", run_id=run.id, objective_id=objective.id, status="misconception")

    states = await service.derive_for_student(user_id="alice")

    assert states[0].current_status == "misconception"
    assert states[0].trend == "regression"
    assert states[0].latest_evidence_event_id == misconception.id
    assert states[0].mastered_at == mastered.created_at
    assert states[0].regressed_at == misconception.created_at


async def test_no_evidence_and_insufficient_evidence_do_not_downgrade(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, objective = await _seed_objective(course_repo)
    mastered = await _event(evidence_repo, uid="ev-1", user_id="alice", run_id=run.id, objective_id=objective.id, status="mastered")
    await _event(evidence_repo, uid="ev-2", user_id="alice", run_id=run.id, objective_id=objective.id, status="insufficient_evidence")
    await _event(evidence_repo, uid="ev-3", user_id="alice", run_id=run.id, objective_id=objective.id, status="not_observed")

    states = await service.derive_for_student(user_id="alice")

    assert states[0].current_status == "mastered"
    assert states[0].latest_evidence_event_id == mastered.id


async def test_learning_brief_prioritizes_current_high_risk_states(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, tuples = await _seed_objective(course_repo, "tuples")
    _, lists = await _seed_objective(course_repo, "lists")
    await _event(evidence_repo, uid="ev-1", user_id="alice", run_id=run.id, objective_id=tuples.id, status="mastered")
    await _event(evidence_repo, uid="ev-2", user_id="alice", run_id=run.id, objective_id=tuples.id, status="struggling")
    await _event(evidence_repo, uid="ev-3", user_id="alice", run_id=lists.course_run_id, objective_id=lists.id, status="mastered")
    await service.derive_for_student(user_id="alice")

    text = await service.format_learning_brief(user_id="alice")

    assert "Tuples Objective: struggling (regression)" in text
    assert "Lists Objective: mastered" in text
    assert text.index("Tuples Objective") < text.index("Lists Objective")


async def test_objective_history_returns_ordered_events_and_transition_rationale(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, objective = await _seed_objective(course_repo)
    await _event(evidence_repo, uid="ev-1", user_id="alice", run_id=run.id, objective_id=objective.id, status="partial")
    await _event(evidence_repo, uid="ev-2", user_id="alice", run_id=run.id, objective_id=objective.id, status="mastered")

    history = await service.objective_history(user_id="alice", objective_id=objective.id)

    assert [event["event_uid"] for event in history["events"]] == ["ev-1", "ev-2"]
    assert "Direct evidence" in history["transitions"][0]["rationale"]
    assert history["transitions"][1]["to_status"] == "mastered"
