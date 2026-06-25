"""ManagerAnalyticsService.get_mastery_grid aggregation."""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import seed_users
from mira.manager.analytics_service import ManagerAnalyticsService
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.manager_analytics_repository import ManagerAnalyticsRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(
        repo._conn,
        (1, "alice"),
        (2, "bob"),
        (3, "carol"),
        (4, "dave"),
    )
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


@pytest.fixture
def service(
    sqlite_repo: SqliteRepository,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> ManagerAnalyticsService:
    return ManagerAnalyticsService(
        repo=sqlite_repo,
        manager_analytics_repo=ManagerAnalyticsRepository(sqlite_repo._conn),
        profile_repo=ProfileRepository(sqlite_repo._conn),
        evidence_repo=evidence_repo,
        course_repo=course_repo,
    )


async def _obj_state(evidence_repo, *, user_id, run_id, objective_id, status):
    await evidence_repo.upsert_objective_state(
        user_id=user_id,
        course_run_id=run_id,
        objective_id=objective_id,
        current_status=status,
        trend="stable",
        latest_evidence_event_id=None,
    )


async def _crit_state(evidence_repo, *, user_id, run_id, objective_id, criterion_id, status):
    await evidence_repo.upsert_criterion_state(
        user_id=user_id,
        course_run_id=run_id,
        objective_id=objective_id,
        criterion_id=criterion_id,
        current_status=status,
        trend="stable",
        latest_evidence_event_id=None,
    )


@pytest.fixture
async def seeded(course_repo: CourseRepository, evidence_repo: EvidenceRepository):
    run = await course_repo.create_run(
        run_uid="run-1", template_id=None, slug="cs1", title="CS1"
    )
    # Module positions intentionally created out of order to test sorting.
    m2 = await course_repo.create_module(
        module_uid="m2", course_run_id=run.id, slug="python-2", title="Python 2", position=1
    )
    m1 = await course_repo.create_module(
        module_uid="m1", course_run_id=run.id, slug="python-1", title="Python 1", position=0
    )
    obj_a = await course_repo.create_objective(
        objective_uid="obj-a", course_run_id=run.id, module_id=m1.id,
        slug="python-types", label="Python types",
    )
    obj_b = await course_repo.create_objective(
        objective_uid="obj-b", course_run_id=run.id, module_id=m2.id,
        slug="loops", label="Loops",
    )
    obj_c = await course_repo.create_objective(
        objective_uid="obj-c", course_run_id=run.id, module_id=None,
        slug="orphan", label="Orphan",
    )
    c1 = await course_repo.create_criterion(obj_a.id, position=0, label="knows what str is")
    c2 = await course_repo.create_criterion(obj_a.id, position=1, label="knows what int is")

    # obj_a: one of each meaningful status across four students.
    await _obj_state(evidence_repo, user_id=1, run_id=run.id, objective_id=obj_a.id, status="mastered")
    await _obj_state(evidence_repo, user_id=2, run_id=run.id, objective_id=obj_a.id, status="partial")
    await _obj_state(evidence_repo, user_id=3, run_id=run.id, objective_id=obj_a.id, status="misconception")
    await _obj_state(evidence_repo, user_id=4, run_id=run.id, objective_id=obj_a.id, status="not_observed")
    # obj_b: a single struggling student.
    await _obj_state(evidence_repo, user_id=1, run_id=run.id, objective_id=obj_b.id, status="struggling")
    # obj_c (no module): insufficient evidence.
    await _obj_state(evidence_repo, user_id=1, run_id=run.id, objective_id=obj_c.id, status="insufficient_evidence")

    # criterion c1: two students mastered; c2: no states (all zero).
    await _crit_state(evidence_repo, user_id=1, run_id=run.id, objective_id=obj_a.id, criterion_id=c1.id, status="mastered")
    await _crit_state(evidence_repo, user_id=2, run_id=run.id, objective_id=obj_a.id, criterion_id=c1.id, status="mastered")

    return {
        "run": run, "m1": m1, "m2": m2,
        "obj_a": obj_a, "obj_b": obj_b, "obj_c": obj_c,
        "c1": c1, "c2": c2,
    }


async def test_modules_grouped_and_ordered_by_position(service, seeded):
    grid = await service.get_mastery_grid()
    titles = [m["module_title"] for m in grid["modules"]]
    # m1 (pos 0), m2 (pos 1), then the synthetic "Ungrouped" bucket last.
    assert titles == ["Python 1", "Python 2", "Ungrouped"]


async def test_objective_rollup_counts(service, seeded):
    grid = await service.get_mastery_grid()
    m1 = next(m for m in grid["modules"] if m["module_title"] == "Python 1")
    obj = next(o for o in m1["objectives"] if o["objective_slug"] == "python-types")
    assert obj["student_count"] == 4
    assert obj["counts"] == {
        "mastered": 1,
        "partial": 1,
        "struggling": 0,
        "misconception": 1,
        "insufficient_evidence": 0,
        "not_observed": 1,
    }


async def test_criteria_nested_with_counts(service, seeded):
    grid = await service.get_mastery_grid()
    m1 = next(m for m in grid["modules"] if m["module_title"] == "Python 1")
    obj = next(o for o in m1["objectives"] if o["objective_slug"] == "python-types")
    labels = [c["label"] for c in obj["criteria"]]
    # ordered by position
    assert labels == ["knows what str is", "knows what int is"]
    c1 = obj["criteria"][0]
    assert c1["counts"]["mastered"] == 2
    # c2 has no states -> all zero
    c2 = obj["criteria"][1]
    assert sum(c2["counts"].values()) == 0


async def test_orphan_objective_in_ungrouped(service, seeded):
    grid = await service.get_mastery_grid()
    ungrouped = next(m for m in grid["modules"] if m["module_title"] == "Ungrouped")
    assert ungrouped["module_id"] is None
    obj = next(o for o in ungrouped["objectives"] if o["objective_slug"] == "orphan")
    assert obj["counts"]["insufficient_evidence"] == 1
    assert obj["criteria"] == []


async def test_empty_when_no_states(service, course_repo):
    run = await course_repo.create_run(
        run_uid="run-empty", template_id=None, slug="empty", title="Empty"
    )
    await course_repo.create_module(
        module_uid="me", course_run_id=run.id, slug="m", title="M", position=0
    )
    grid = await service.get_mastery_grid()
    # No objectives at all -> no modules emitted (only modules with objectives appear).
    assert grid["modules"] == []
