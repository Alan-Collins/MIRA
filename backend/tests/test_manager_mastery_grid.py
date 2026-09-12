"""ManagerAnalyticsService.get_mastery_grid aggregation."""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import seed_users
from mira.manager.analytics_service import ManagerAnalyticsService
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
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
async def seeded(sqlite_repo, course_repo: CourseRepository, evidence_repo: EvidenceRepository):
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
    m3 = await course_repo.create_module(
        module_uid="m3", course_run_id=run.id, slug="python-3", title="Python 3", position=2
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
        objective_uid="obj-c", course_run_id=run.id, module_id=m3.id,
        slug="orphan", label="Orphan",
    )
    c1 = await course_repo.create_criterion(obj_a.id, position=0, label="knows what str is")
    c2 = await course_repo.create_criterion(obj_a.id, position=1, label="knows what int is")

    # obj_a, by criterion progress: alice both criteria (mastered), bob one of two
    # (partial), carol struggling, dave assessed with nothing observed.
    for user_id, statuses in ((1, {c1: "mastered", c2: "mastered"}), (2, {c1: "mastered"}), (3, {c1: "struggling"})):
        for criterion, status in statuses.items():
            await _crit_state(evidence_repo, user_id=user_id, run_id=run.id, objective_id=obj_a.id,
                              criterion_id=criterion.id, status=status)
        # The stored objective status is deliberately *not* what the grid reads.
        await _obj_state(evidence_repo, user_id=user_id, run_id=run.id, objective_id=obj_a.id,
                         status="misconception")
    await _obj_state(evidence_repo, user_id=4, run_id=run.id, objective_id=obj_a.id, status="not_observed")
    # Alice also holds an open misconception on c1 — alongside her mastery, not instead of it.
    await sqlite_repo.ensure_session("conv-alice", kind="student", user_id="1")
    await evidence_repo.append_event(
        event_uid="ev-mis", user_id="1", course_run_id=run.id, objective_id=obj_a.id,
        criterion_id=c1.id, exercise_id=None, conv_id="conv-alice", session_id=None,
        status="misconception", evidence_kind="explanation", evidence_excerpt="x",
        interpretation="thinks str is numeric", confidence="high",
    )
    # obj_b (no criteria, a legacy row): a single struggling student.
    await _obj_state(evidence_repo, user_id=1, run_id=run.id, objective_id=obj_b.id, status="struggling")
    # obj_c (no criteria): retired insufficient_evidence reads as not observed.
    await _obj_state(evidence_repo, user_id=1, run_id=run.id, objective_id=obj_c.id, status="insufficient_evidence")

    return {
        "run": run, "m1": m1, "m2": m2, "m3": m3,
        "obj_a": obj_a, "obj_b": obj_b, "obj_c": obj_c,
        "c1": c1, "c2": c2,
    }


def _obj(grid, module_title, slug):
    module = next(m for m in grid["modules"] if m["module_title"] == module_title)
    return next(o for o in module["objectives"] if o["objective_slug"] == slug)


async def test_modules_grouped_and_ordered_by_position(service, seeded):
    grid = await service.get_mastery_grid()
    titles = [m["module_title"] for m in grid["modules"]]
    # Modules appear in position order (0, 1, 2).
    assert titles == ["Python 1", "Python 2", "Python 3"]


async def test_objective_counts_come_from_criterion_progress(service, seeded):
    obj = _obj(await service.get_mastery_grid(), "Python 1", "python-types")
    assert obj["student_count"] == 4
    assert obj["counts"] == {
        "mastered": 1,
        "partial": 1,
        "struggling": 1,
        "not_observed": 1,
        "misconception": 1,
    }


async def test_the_status_columns_sum_to_the_shown_denominator(service, seeded):
    obj = _obj(await service.get_mastery_grid(), "Python 1", "python-types")
    counts = obj["counts"]
    assert counts["mastered"] + counts["partial"] + counts["struggling"] + counts["not_observed"] == obj["student_count"]


async def test_criteria_nested_with_counts_and_their_own_denominator(service, seeded):
    obj = _obj(await service.get_mastery_grid(), "Python 1", "python-types")
    assert [c["label"] for c in obj["criteria"]] == ["knows what str is", "knows what int is"]
    c1, c2 = obj["criteria"]
    assert c1["student_count"] == 3
    assert c1["counts"] == {"mastered": 2, "partial": 0, "struggling": 1, "not_observed": 0, "misconception": 1}
    assert [e["username"] for e in c1["rosters"]["misconception"]] == ["alice"]
    assert c2["student_count"] == 1
    assert c2["counts"]["mastered"] == 1


async def test_an_objective_without_criteria_reads_its_stored_status(service, seeded):
    assert _obj(await service.get_mastery_grid(), "Python 2", "loops")["counts"]["struggling"] == 1
    orphan = _obj(await service.get_mastery_grid(), "Python 3", "orphan")
    assert orphan["counts"]["not_observed"] == 1
    assert "insufficient_evidence" not in orphan["counts"]
    assert orphan["criteria"] == []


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
