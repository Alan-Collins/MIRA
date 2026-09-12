"""Authoring insights and the by-exercise transcript list.

Criterion Bottlenecks is the per-exercise outcome keyed by criterion: across the
exercises that target a criterion, how many assessed students demonstrated it,
partly showed it, or showed none of it — ranked by the share with none, which is
the question an author can act on ("which criterion do our exercises fail to
draw out"). The per-exercise criterion scoring that used to live here is the
drill-down on the per-exercise table now.
"""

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


async def _event(evidence_repo, *, uid, user_id, run_id, objective_id, criterion_id, exercise_id,
                 conv_id, status, text="y"):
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
        interpretation=text,
        confidence="high",
        source_json={},
    )


@pytest.fixture
async def seeded(sqlite_repo, course_repo, evidence_repo, exercise_repo):
    """
    - "Types Drill" targets c1: alice mastered it, bob partly (and surfaced a
      misconception), carol's summarised session showed nothing.
    - "Int Drill" targets c2: carol's session reached it only as `not_observed`.
    - c3 is targeted by no exercise.
    """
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
    c3 = await course_repo.create_criterion(obj.id, position=2, label="knows float")

    ex = await exercise_repo.create(
        kind="python", title="Types Drill", slug="types-drill",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["types"]',
        objective_criteria_uids_json=f'{{"types": ["{c1.criterion_uid}"]}}',
    )
    ex2 = await exercise_repo.create(
        kind="python", title="Int Drill", slug="int-drill",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["types"]',
        objective_criteria_uids_json=f'{{"types": ["{c2.criterion_uid}"]}}',
    )

    for uid, conv, exercise in (
        (1, "ex-alice", ex), (2, "ex-bob", ex), (3, "ex-carol", ex), (3, "ex2-carol", ex2),
    ):
        await sqlite_repo.ensure_session(conv, kind="pair_coder", user_id=str(uid))
        await sqlite_repo.set_session_exercise(conv, exercise.id)
        await sqlite_repo.append_message(conv, "user", "hi")
        await sqlite_repo.set_last_summarized_message_id(conv, 1)

    common = {"run_id": run.id, "objective_id": obj.id}
    await _event(evidence_repo, uid="e1", user_id=1, criterion_id=c1.id, exercise_id=ex.id,
                 conv_id="ex-alice", status="mastered", **common)
    await _event(evidence_repo, uid="e2", user_id=2, criterion_id=c1.id, exercise_id=ex.id,
                 conv_id="ex-bob", status="partial", **common)
    await _event(evidence_repo, uid="e2m", user_id=2, criterion_id=c1.id, exercise_id=ex.id,
                 conv_id="ex-bob", status="misconception", text="thinks str is numeric", **common)
    await _event(evidence_repo, uid="e3", user_id=3, criterion_id=c2.id, exercise_id=ex2.id,
                 conv_id="ex2-carol", status="not_observed", **common)

    return {"run": run, "module": module, "obj": obj, "c1": c1, "c2": c2, "c3": c3, "ex": ex, "ex2": ex2}


def _names(roster) -> list[str]:
    return sorted(entry["username"] for entry in roster)


async def test_bottlenecks_count_the_per_exercise_outcome_by_criterion(service, seeded):
    data = await service.get_authoring_insights()
    c1 = next(row for row in data["criterion_bottlenecks"] if row["criterion_id"] == seeded["c1"].id)

    assert c1["exercise_count"] == 1
    assert c1["student_count"] == 3
    assert c1["mastered_count"] == 1
    assert c1["partial_count"] == 1
    assert c1["none_count"] == 1
    assert c1["misconception_count"] == 1
    assert c1["none_rate"] == pytest.approx(1 / 3)
    assert _names(c1["rosters"]["none"]) == ["carol"]
    assert _names(c1["rosters"]["misconception"]) == ["bob"]


async def test_bottlenecks_rank_the_criterion_exercises_fail_to_draw_out_first(service, seeded):
    rows = (await service.get_authoring_insights())["criterion_bottlenecks"]
    assert [row["criterion_id"] for row in rows] == [seeded["c2"].id, seeded["c1"].id]
    assert rows[0]["none_rate"] == 1.0


async def test_the_per_exercise_scoring_moved_to_the_exercise_row(service, seeded):
    assert "per_exercise_criteria" not in await service.get_authoring_insights()


async def test_coverage_gaps_flag_untargeted_criteria(service, seeded):
    gaps = {r["criterion_id"]: r for r in (await service.get_authoring_insights())["coverage_gaps"]}
    assert seeded["c1"].id not in gaps
    assert gaps[seeded["c3"].id]["reason"] == "untargeted"


async def test_a_not_observed_event_is_not_an_observation(service, seeded):
    """c2 is targeted and its only evidence says the session never reached it."""
    gaps = {r["criterion_id"]: r for r in (await service.get_authoring_insights())["coverage_gaps"]}
    assert gaps[seeded["c2"].id]["reason"] == "never_observed"


async def test_exercise_history_labels_each_conversation(service, seeded):
    data = await service.get_exercise_history(seeded["ex"].id)
    assert data["targeted_criteria_count"] == 1
    items = {item["conv_id"]: item for item in data["items"]}

    assert items["ex-alice"]["mastery_rollup"] == "all"
    assert items["ex-bob"]["mastery_rollup"] == "some"
    assert items["ex-carol"]["mastery_rollup"] == "none"
    assert items["ex-alice"]["mastery_counts"]["mastered"] == 1
    assert items["ex-alice"]["user_id"] == "alice"


async def test_exercise_history_marks_a_misconception_without_hiding_the_progress(service, seeded):
    """Bob's misconception was written after his partial event; the old
    latest-event rule reported the criterion as a misconception."""
    items = {item["conv_id"]: item for item in (await service.get_exercise_history(seeded["ex"].id))["items"]}
    assert items["ex-bob"]["mastery_counts"]["partial"] == 1
    assert items["ex-bob"]["misconception_count"] == 1
    assert items["ex-alice"]["misconception_count"] == 0


async def test_exercise_history_unknown_exercise_404(service, seeded):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        await service.get_exercise_history(999999)
    assert exc.value.status_code == 404
