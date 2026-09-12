"""Mastery over time — the one question the learning reports could not answer.

Every learning table is a snapshot of now. Spend has a trend chart with a
7/30/90-day selector; mastery had nothing, so a manager mid-semester could not
tell whether the class was moving. The evidence ledger stamps every event, so
the series was always derivable.
"""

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
    await seed_users(repo._conn, (1, "alice"), (2, "bob"))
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
def service(sqlite_repo, evidence_repo, course_repo) -> ManagerAnalyticsService:
    return ManagerAnalyticsService(
        repo=sqlite_repo,
        profile_repo=ProfileRepository(sqlite_repo._conn),
        evidence_repo=evidence_repo,
        course_repo=course_repo,
    )


@pytest.fixture
async def seeded(sqlite_repo, course_repo, evidence_repo):
    run = await course_repo.create_run(run_uid="run-1", template_id=None, slug="cs1", title="CS1")
    module = await course_repo.create_module(
        module_uid="m1", course_run_id=run.id, slug="mod-1", title="Module 1", position=0
    )
    tuples = await course_repo.create_objective(
        objective_uid="obj-a", course_run_id=run.id, module_id=module.id,
        slug="tuple-mutability", label="Tuple mutability",
    )
    loops = await course_repo.create_objective(
        objective_uid="obj-b", course_run_id=run.id, module_id=module.id,
        slug="loops", label="Loops",
    )
    criterion_for = {
        tuples.id: await course_repo.create_criterion(tuples.id, position=0, label="explains immutability"),
        loops.id: await course_repo.create_criterion(loops.id, position=0, label="traces a loop"),
    }

    async def _event(uid, user_id, objective, status, created_at):
        await sqlite_repo.ensure_session(f"conv-{uid}", kind="student", user_id=user_id)
        await evidence_repo.append_event(
            event_uid=uid,
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective.id,
            criterion_id=criterion_for[objective.id].id,
            exercise_id=None,
            conv_id=f"conv-{uid}",
            session_id=None,
            status=status,
            evidence_kind="explanation",
            evidence_excerpt="x",
            interpretation="y",
            confidence="high",
        )
        await sqlite_repo._conn.execute(
            "UPDATE learning_evidence_events SET created_at = ? WHERE event_uid = ?",
            (created_at, uid),
        )
        await sqlite_repo._conn.commit()

    await _event("e1", "1", tuples, "mastered", "2026-08-10T09:00:00+00:00")
    await _event("e2", "2", tuples, "misconception", "2026-08-10T10:00:00+00:00")
    # A second mastery for the same student and criterion must not double-count.
    await _event("e3", "1", tuples, "mastered", "2026-08-12T09:00:00+00:00")
    await _event("e4", "2", loops, "mastered", "2026-08-12T11:00:00+00:00")
    return {"run": run, "tuples": tuples, "loops": loops, "module": module}


def _by_date(payload):
    return {point["date"]: point for point in payload["points"]}


async def test_mastery_accumulates_across_the_series(service, seeded):
    payload = await service.get_mastery_trend(since="2026-08-09", until="2026-08-13")
    points = _by_date(payload)

    assert points["2026-08-09"]["mastered_total"] == 0
    assert points["2026-08-10"]["mastered_total"] == 1
    # Alice re-demonstrating the same criterion is not a second mastery.
    assert points["2026-08-11"]["mastered_total"] == 1
    assert points["2026-08-12"]["mastered_total"] == 2


async def test_every_day_in_the_window_has_a_point(service, seeded):
    """A gap-free series is what makes a line chart honest — a day with no
    evidence is a flat stretch, not a missing sample."""
    payload = await service.get_mastery_trend(since="2026-08-09", until="2026-08-13")
    assert [point["date"] for point in payload["points"]] == [
        "2026-08-09", "2026-08-10", "2026-08-11", "2026-08-12", "2026-08-13",
    ]


async def test_the_series_carries_what_happened_on_each_day(service, seeded):
    points = _by_date(await service.get_mastery_trend(since="2026-08-09", until="2026-08-13"))

    assert points["2026-08-10"]["newly_mastered"] == 1
    assert points["2026-08-10"]["misconceptions_raised"] == 1
    assert points["2026-08-12"]["newly_mastered"] == 1
    assert points["2026-08-11"]["newly_mastered"] == 0


async def test_the_denominator_says_what_mastery_is_out_of(service, seeded):
    """A rising line means nothing without the total it is climbing toward."""
    payload = await service.get_mastery_trend(since="2026-08-09", until="2026-08-13")
    # Two students who use MIRA × two criteria.
    assert payload["possible_pairs"] == 4


async def test_a_module_filter_scopes_the_series(service, seeded, course_repo):
    other = await course_repo.create_module(
        module_uid="m2", course_run_id=seeded["run"].id, slug="mod-2", title="Module 2", position=1
    )
    payload = await service.get_mastery_trend(
        since="2026-08-09", until="2026-08-13", module_id=other.id
    )
    assert all(point["mastered_total"] == 0 for point in payload["points"])
    assert payload["possible_pairs"] == 0


async def test_an_empty_deployment_still_returns_a_series(service):
    payload = await service.get_mastery_trend(since="2026-08-09", until="2026-08-11")
    assert [point["mastered_total"] for point in payload["points"]] == [0, 0, 0]


async def test_mastery_shown_with_mentor_help_does_not_move_the_line(service, seeded, sqlite_repo, evidence_repo):
    """The state machine holds assisted mastery at partial; the trend agrees."""
    await sqlite_repo.ensure_session("conv-assisted", kind="student", user_id="2")
    criterion = (await CourseRepository(sqlite_repo._conn).list_criteria_for_objective(seeded["tuples"].id))[0]
    await evidence_repo.append_event(
        event_uid="e-assisted", user_id="2", course_run_id=seeded["run"].id,
        objective_id=seeded["tuples"].id, criterion_id=criterion.id, exercise_id=None,
        conv_id="conv-assisted", session_id=None, status="mastered", evidence_kind="explanation",
        evidence_excerpt="x", interpretation="y", confidence="high",
        source_json={"assistance_context": "mentor_popup"},
    )
    await sqlite_repo._conn.execute(
        "UPDATE learning_evidence_events SET created_at = '2026-08-12T12:00:00+00:00'"
        " WHERE event_uid = 'e-assisted'"
    )
    await sqlite_repo._conn.commit()
    payload = await service.get_mastery_trend(since="2026-08-09", until="2026-08-13")
    assert payload["points"][-1]["mastered_total"] == 2
