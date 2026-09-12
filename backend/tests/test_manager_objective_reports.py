"""Objective reports: where the class stands on each goal, and what to reteach.

The stored objective status folds two independent facts into one word — an open
misconception *replaces* the criterion roll-up, and a same-session contradiction
is recorded as a regression. These reports keep them apart: **criterion
progress** ("n of m mastered") beside an **open misconception** count, and a
regression only when mastery earned in one session is contradicted with high
confidence in a later one.

States are derived here by the real `LearningStateService`, so the fixtures
exercise exactly what production stores.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import seed_users
from mira.learning.state_service import LearningStateService
from mira.manager.analytics_service import ManagerAnalyticsService
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"), (2, "bob"), (3, "carol"), (4, "dave"))
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def evidence_repo(sqlite_repo) -> EvidenceRepository:
    return EvidenceRepository(sqlite_repo._conn)


@pytest.fixture
def course_repo(sqlite_repo) -> CourseRepository:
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
async def world(sqlite_repo, evidence_repo, course_repo):
    run = await course_repo.create_run(run_uid="run-1", template_id=None, slug="cs1", title="CS1")
    module = await course_repo.create_module(
        module_uid="m1", course_run_id=run.id, slug="mod-1", title="Module 1", position=0
    )
    objective = await course_repo.create_objective(
        objective_uid="obj-a", course_run_id=run.id, module_id=module.id,
        slug="bash-command-structure", label="Bash command structure",
    )
    c1 = await course_repo.create_criterion(objective.id, position=0, label="short vs long flags")
    c2 = await course_repo.create_criterion(objective.id, position=1, label="flag equivalence")
    states = LearningStateService(evidence_repo=evidence_repo, course_repo=course_repo)
    counter = {"n": 0}

    async def record(user_id, conv_id, status, *, criterion=None, created_at=None,
                     confidence="high", interpretation="y"):
        counter["n"] += 1
        uid = f"ev-{counter['n']}"
        await sqlite_repo.ensure_session(conv_id, kind="student", user_id=str(user_id))
        await evidence_repo.append_event(
            event_uid=uid, user_id=str(user_id), course_run_id=run.id,
            objective_id=objective.id, criterion_id=criterion.id if criterion else None,
            exercise_id=None, conv_id=conv_id, session_id=None, status=status,
            evidence_kind="student_statement", evidence_excerpt="x",
            interpretation=interpretation, confidence=confidence,
        )
        if created_at:
            await sqlite_repo._conn.execute(
                "UPDATE learning_evidence_events SET created_at = ? WHERE event_uid = ?",
                (created_at, uid),
            )
            await sqlite_repo._conn.commit()

    async def derive(user_id):
        await states.derive_for_student(user_id=str(user_id), course_run_id=run.id)

    return {
        "run": run, "module": module, "objective": objective, "c1": c1, "c2": c2,
        "record": record, "derive": derive,
    }


@pytest.fixture
async def cohort(world):
    """alice: both criteria mastered plus a misconception, all in one session —
    the production case. bob: one criterion of two. carol: struggling only."""
    record, c1, c2 = world["record"], world["c1"], world["c2"]
    await record(1, "alice-s1", "mastered", criterion=c1, created_at="2026-08-01T10:00:00+00:00")
    await record(1, "alice-s1", "mastered", criterion=c2, created_at="2026-08-01T10:01:00+00:00")
    await record(1, "alice-s1", "misconception", criterion=c1, created_at="2026-08-01T10:02:00+00:00",
                 interpretation="thinks long flags must be piped")
    await record(2, "bob-s1", "mastered", criterion=c1, created_at="2026-08-02T10:00:00+00:00")
    await record(3, "carol-s1", "struggling", criterion=c1, created_at="2026-08-03T10:00:00+00:00")
    for user_id in (1, 2, 3):
        await world["derive"](user_id)
    return world


def _status(payload, username):
    return next(row for row in payload["objectives"]["status_by_student"] if row["username"] == username)


# ── Status by Student ────────────────────────────────────────────────────────


async def test_a_misconception_no_longer_hides_the_criterion_progress(service, cohort):
    alice = _status(await service.get_overview(), "alice")

    assert alice["progress"] == {"status": "mastered", "mastered": 2, "total": 2}
    assert alice["open_misconception_count"] == 1


async def test_progress_is_measured_against_the_whole_rubric(service, cohort):
    bob = _status(await service.get_overview(), "bob")
    assert bob["progress"] == {"status": "partial", "mastered": 1, "total": 2}
    assert bob["open_misconception_count"] == 0


async def test_same_session_mastery_and_misconception_is_not_shown_as_a_regression(service, cohort):
    """The stored trend says `regression`; nothing was held and then lost."""
    alice = _status(await service.get_overview(), "alice")
    assert alice["trend"] != "regression"


# ── Objective Mastery Distribution ───────────────────────────────────────────


async def test_the_distribution_columns_add_up_to_the_students_with_evidence(service, cohort):
    row = (await service.get_overview())["objectives"]["mastery_distribution"][0]

    assert row["student_count"] == 3
    assert row["mastered_count"] == 1
    assert row["partial_count"] == 1
    assert row["struggling_count"] == 1
    assert row["not_observed_count"] == 0
    assert (
        row["mastered_count"] + row["partial_count"] + row["struggling_count"] + row["not_observed_count"]
        == row["student_count"]
    )
    assert "insufficient_evidence_count" not in row


async def test_the_misconception_column_overlaps_the_progress_columns(service, cohort):
    row = (await service.get_overview())["objectives"]["mastery_distribution"][0]
    assert row["misconception_count"] == 1
    assert [e["username"] for e in row["rosters"]["mastered"]] == ["alice"]
    assert [e["username"] for e in row["rosters"]["misconception"]] == ["alice"]


# ── Regressions ──────────────────────────────────────────────────────────────


async def test_a_later_high_confidence_contradiction_is_a_regression(service, cohort):
    await cohort["record"](2, "bob-s2", "struggling", criterion=cohort["c1"],
                           created_at="2026-08-09T10:00:00+00:00")
    await cohort["derive"](2)
    overview = await service.get_overview()

    rows = overview["objectives"]["regressions"]
    assert [row["regressed_count"] for row in rows] == [1]
    sessions = rows[0]["rosters"]["sessions"]
    assert [entry["detail"].split(" ")[0] for entry in sessions] == ["Earned", "Lost"]
    assert sessions[0]["evidence_link"].startswith("mira://evidence?conv_id=bob-s1")
    assert sessions[1]["evidence_link"].startswith("mira://evidence?conv_id=bob-s2")
    assert _status(overview, "bob")["trend"] == "regression"
    assert overview["headline"]["objectives_with_regressions"] == 1


async def test_same_session_contradictions_are_not_listed_as_regressions(service, cohort):
    assert (await service.get_overview())["objectives"]["regressions"] == []


async def test_a_low_confidence_later_contradiction_is_not_a_regression(service, cohort):
    await cohort["record"](2, "bob-s2", "misconception", criterion=cohort["c1"],
                           created_at="2026-08-09T10:00:00+00:00", confidence="medium")
    await cohort["derive"](2)
    assert (await service.get_overview())["objectives"]["regressions"] == []


# ── Mastery trend ────────────────────────────────────────────────────────────


async def test_the_trend_counts_unassisted_criterion_masteries(service, cohort):
    trend = await service.get_mastery_trend(since="2026-08-01", until="2026-08-03")
    points = {point["date"]: point for point in trend["points"]}

    # alice's two criteria on the 1st, bob's one on the 2nd.
    assert points["2026-08-01"]["mastered_total"] == 2
    assert points["2026-08-02"]["mastered_total"] == 3
    assert points["2026-08-01"]["misconceptions_raised"] == 1


async def test_the_trend_denominator_is_mira_users_times_criteria(service, cohort):
    """dave has no session anywhere, so he is not part of what mastery is out of."""
    trend = await service.get_mastery_trend(since="2026-08-01", until="2026-08-03")
    assert trend["possible_pairs"] == 3 * 2


async def test_a_row_names_every_status_the_page_filter_can_find_it_under(service, cohort):
    """Filtering by "misconception" and by "mastered" should both find alice —
    the page filter used to read the stored status, which only ever said one."""
    overview = await service.get_overview()
    assert _status(overview, "alice")["statuses"] == ["mastered", "misconception"]
    assert _status(overview, "bob")["statuses"] == ["partial"]
