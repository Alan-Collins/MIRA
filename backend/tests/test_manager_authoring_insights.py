"""Deterministic authoring/coaching insights (A1-A3) and by-exercise history (A8).

All evidence-derived (no manager pipeline): per-exercise criterion scoring,
cohort criterion bottlenecks, coverage gaps, and the by-exercise transcript list
with at-a-glance mastery labels."""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import seed_users
from mira.manager.analytics_service import ManagerAnalyticsService
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"), (2, "bob"), (3, "carol"))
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
def exercise_repo(sqlite_repo: SqliteRepository) -> ExerciseRepository:
    return ExerciseRepository(sqlite_repo._conn)


@pytest.fixture
def service(sqlite_repo, evidence_repo, course_repo, exercise_repo) -> ManagerAnalyticsService:
    return ManagerAnalyticsService(
        repo=sqlite_repo,
        profile_repo=ProfileRepository(sqlite_repo._conn),
        evidence_repo=evidence_repo,
        exercise_repo=exercise_repo,
        course_repo=course_repo,
    )


async def _event(evidence_repo, *, uid, user_id, run_id, objective_id, criterion_id, exercise_id, conv_id, status):
    await evidence_repo.append_event(
        event_uid=uid,
        user_id=str(user_id),
        course_run_id=run_id,
        objective_id=objective_id,
        criterion_id=criterion_id,
        exercise_id=exercise_id,
        conv_id=conv_id,
        session_id=f"{user_id}-s1",
        status=status,
        evidence_kind="student_explanation",
        evidence_excerpt="x",
        interpretation="y",
        confidence="high",
        source_json={},
    )


@pytest.fixture
async def seeded(sqlite_repo, course_repo, evidence_repo, exercise_repo):
    run = await course_repo.create_run(run_uid="run-1", template_id=None, slug="cs1", title="CS1")
    module = await course_repo.create_module(
        module_uid="m1", course_run_id=run.id, slug="types", title="Types", position=0
    )
    obj = await course_repo.create_objective(
        objective_uid="obj-a", course_run_id=run.id, module_id=module.id,
        slug="types", label="Types",
    )
    c1 = await course_repo.create_criterion(obj.id, position=0, label="knows str")
    c2 = await course_repo.create_criterion(obj.id, position=1, label="knows int")

    # Exercise targets ONLY c1 of objective "types".
    ex = await exercise_repo.create(
        kind="python", title="Types Drill", slug="types-drill",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["types"]',
        objective_criteria_uids_json=f'{{"types": ["{c1.criterion_uid}"]}}',
    )

    # Three students attempted the exercise (sessions establish attempters).
    for uid, conv in ((1, "ex-alice"), (2, "ex-bob"), (3, "ex-carol")):
        await sqlite_repo.ensure_session(conv, kind="pair_coder", user_id=str(uid))
        await sqlite_repo.set_session_exercise(conv, ex.id)
        await sqlite_repo.append_message(conv, "user", "hi")
        await sqlite_repo.set_last_summarized_message_id(conv, 1)

    # c1 verdicts attributable to the exercise: alice mastered, bob partial, carol none.
    await _event(evidence_repo, uid="e1", user_id=1, run_id=run.id, objective_id=obj.id,
                 criterion_id=c1.id, exercise_id=ex.id, conv_id="ex-alice", status="mastered")
    await _event(evidence_repo, uid="e2", user_id=2, run_id=run.id, objective_id=obj.id,
                 criterion_id=c1.id, exercise_id=ex.id, conv_id="ex-bob", status="partial")

    # Cohort criterion states for the bottleneck ranking.
    for uid, status in ((1, "mastered"), (2, "partial"), (3, "struggling")):
        await evidence_repo.upsert_criterion_state(
            user_id=str(uid), course_run_id=run.id, objective_id=obj.id,
            criterion_id=c1.id, current_status=status, trend="stable",
            latest_evidence_event_id=None,
        )

    return {"run": run, "module": module, "obj": obj, "c1": c1, "c2": c2, "ex": ex}


async def test_per_exercise_criteria_counts_and_not_observed(service, seeded):
    data = await service.get_authoring_insights()
    rows = {r["exercise_id"]: r for r in data["per_exercise_criteria"]}
    ex_row = rows[seeded["ex"].id]
    assert ex_row["attempted_count"] == 3
    # Only the targeted criterion c1 appears.
    assert [c["criterion_id"] for c in ex_row["criteria"]] == [seeded["c1"].id]
    counts = ex_row["criteria"][0]["counts"]
    assert counts["mastered"] == 1
    assert counts["partial"] == 1
    assert counts["not_observed"] == 1  # carol attempted but produced no c1 event


async def test_criterion_bottlenecks_ranked_by_stall_rate(service, seeded):
    data = await service.get_authoring_insights()
    bottlenecks = {r["criterion_id"]: r for r in data["criterion_bottlenecks"]}
    c1 = bottlenecks[seeded["c1"].id]
    assert c1["student_count"] == 3
    assert c1["stalled_count"] == 2  # partial + struggling
    assert c1["mastered_count"] == 1
    assert c1["stall_rate"] == pytest.approx(2 / 3)


async def test_coverage_gaps_flag_untargeted_criterion(service, seeded):
    data = await service.get_authoring_insights()
    gaps = {r["criterion_id"]: r for r in data["coverage_gaps"]}
    # c2 is targeted by no exercise -> untargeted gap. c1 is targeted and observed -> not a gap.
    assert seeded["c1"].id not in gaps
    assert gaps[seeded["c2"].id]["reason"] == "untargeted"


async def test_exercise_history_labels_each_conversation(service, seeded):
    data = await service.get_exercise_history(seeded["ex"].id)
    assert data["targeted_criteria_count"] == 1
    rollups = {item["conv_id"]: item["mastery_rollup"] for item in data["items"]}
    assert rollups["ex-alice"] == "all_mastered"  # mastered the 1 targeted criterion
    assert rollups["ex-bob"] == "partial"  # observed but not mastered
    assert rollups["ex-carol"] == "not_observed"  # attempted, no targeted-criterion event
    alice = next(i for i in data["items"] if i["conv_id"] == "ex-alice")
    assert alice["mastery_counts"]["mastered"] == 1
    assert alice["user_id"] == "alice"


async def test_exercise_history_unknown_exercise_404(service, seeded):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        await service.get_exercise_history(999999)
    assert exc.value.status_code == 404
