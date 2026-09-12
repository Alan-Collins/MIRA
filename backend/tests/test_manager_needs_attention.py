"""The triage view: which students to talk to.

A student is flagged for a **struggling** objective, an **open misconception**,
a **regression** (mastery earned in one session, contradicted with high
confidence in a later one), or for going **quiet for 7 days** after starting.
Being partway through an objective is not a warning: mid-course that is almost
everyone, and flagging it buried the students actually in trouble.

Students who have never used MIRA are left out. Not every student in a class
uses it, so their empty rows describe the class, not a problem.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from .conftest import seed_users
from mira.learning.state_service import LearningStateService
from mira.manager.analytics_service import ManagerAnalyticsService
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository

AT = datetime(2026, 8, 20, tzinfo=timezone.utc)


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(
        repo._conn,
        (1, "alice"), (2, "bob"), (3, "carol"), (4, "dave"), (5, "erin"), (6, "frank"),
    )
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
async def seeded(sqlite_repo, course_repo, evidence_repo):
    """
    - alice: mastered tuples, partial on loops, active — nothing to worry about.
    - bob: mastered tuples, then contradicted it with a misconception in a later
      session; struggling on loops after a mentor popup. Everything at once.
    - erin: struggling on loops, nothing else.
    - frank: mastered everything, but silent for ten days.
    - carol: opened a session, never assessed, silent for ten days.
    - dave: never used MIRA.
    """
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
    crit = {
        tuples.id: await course_repo.create_criterion(tuples.id, position=0, label="immutability"),
        loops.id: await course_repo.create_criterion(loops.id, position=0, label="tracing"),
    }
    states = LearningStateService(evidence_repo=evidence_repo, course_repo=course_repo)
    counter = {"n": 0}

    async def session(user_id, conv_id, when):
        await sqlite_repo.ensure_session(conv_id, kind="student", user_id=str(user_id))
        await sqlite_repo.append_message(conv_id, "user", "hello")
        await sqlite_repo._conn.execute("UPDATE messages SET ts = ? WHERE conv_id = ?", (when, conv_id))
        await sqlite_repo._conn.execute("UPDATE sessions SET created_at = ? WHERE conv_id = ?", (when, conv_id))
        await sqlite_repo._conn.commit()

    async def record(user_id, conv_id, objective, status, when, *, context=None, text="y"):
        counter["n"] += 1
        uid = f"ev-{counter['n']}"
        await evidence_repo.append_event(
            event_uid=uid, user_id=str(user_id), course_run_id=run.id,
            objective_id=objective.id, criterion_id=crit[objective.id].id, exercise_id=None,
            conv_id=conv_id, session_id=None, status=status, evidence_kind="explanation",
            evidence_excerpt="x", interpretation=text, confidence="high",
            source_json={"assistance_context": context} if context else None,
        )
        await sqlite_repo._conn.execute(
            "UPDATE learning_evidence_events SET created_at = ? WHERE event_uid = ?", (when, uid)
        )
        await sqlite_repo._conn.commit()

    recent, old = "2026-08-18T10:00:00+00:00", "2026-08-10T10:00:00+00:00"

    await session(1, "alice-1", recent)
    await record(1, "alice-1", tuples, "mastered", recent)
    await record(1, "alice-1", loops, "partial", recent)

    await session(2, "bob-1", "2026-08-01T10:00:00+00:00")
    await record(2, "bob-1", tuples, "mastered", "2026-08-01T10:00:00+00:00")
    await session(2, "bob-2", recent)
    await record(2, "bob-2", tuples, "misconception", recent, text="thinks tuples can grow")
    await record(2, "bob-2", loops, "struggling", recent, context="mentor_popup")

    await session(5, "erin-1", recent)
    await record(5, "erin-1", loops, "struggling", recent)

    await session(6, "frank-1", old)
    await record(6, "frank-1", tuples, "mastered", old)
    await record(6, "frank-1", loops, "mastered", old)

    await session(3, "carol-1", old)

    for user_id in (1, 2, 5, 6):
        await states.derive_for_student(user_id=str(user_id), course_run_id=run.id)
    return {"run": run, "tuples": tuples, "loops": loops}


def _by_name(payload) -> dict:
    return {row["username"]: row for row in payload["students"]}


async def test_counts_every_signal_on_one_row(service, seeded):
    bob = _by_name(await service.get_needs_attention(at=AT))["bob"]

    assert bob["struggling_count"] == 1
    assert bob["open_misconception_count"] == 1
    assert bob["regression_count"] == 1
    assert bob["popup_count"] == 1
    assert bob["flagged"] is True


async def test_partial_progress_alone_does_not_flag_a_student(service, seeded):
    alice = _by_name(await service.get_needs_attention(at=AT))["alice"]
    assert alice["flagged"] is False
    assert alice["struggling_count"] == 0
    assert alice["objectives"] == []


async def test_progress_counts_mastered_criteria_across_the_course(service, seeded):
    rows = _by_name(await service.get_needs_attention(at=AT))
    assert rows["alice"]["progress"] == {"mastered": 1, "total": 2}
    assert rows["frank"]["progress"] == {"mastered": 2, "total": 2}


async def test_a_student_silent_for_a_week_is_flagged_and_says_when(service, seeded):
    frank = _by_name(await service.get_needs_attention(at=AT))["frank"]
    assert frank["inactive"] is True
    assert frank["flagged"] is True
    assert frank["last_active"].startswith("2026-08-10")


async def test_an_active_student_is_not_inactive(service, seeded):
    assert _by_name(await service.get_needs_attention(at=AT))["alice"]["inactive"] is False


async def test_a_student_who_opened_sessions_but_was_never_assessed_is_marked(service, seeded):
    carol = _by_name(await service.get_needs_attention(at=AT))["carol"]
    assert carol["never_assessed"] is True
    assert carol["inactive"] is True


async def test_students_who_never_used_mira_are_left_out(service, seeded):
    rows = _by_name(await service.get_needs_attention(at=AT))
    assert "dave" not in rows
    assert "admin" not in rows


async def test_rows_follow_the_fixed_priority_order(service, seeded):
    """struggling → open misconceptions → regressed → inactive → not finished."""
    names = [row["username"] for row in (await service.get_needs_attention(at=AT))["students"]]
    assert names.index("bob") < names.index("erin") < names.index("carol")
    assert names.index("erin") < names.index("frank")
    assert names[-1] == "alice"


async def test_lists_the_objectives_behind_the_flags_with_their_progress(service, seeded):
    bob = _by_name(await service.get_needs_attention(at=AT))["bob"]
    objectives = {row["objective_label"]: row for row in bob["objectives"]}

    assert set(objectives) == {"Tuple mutability", "Loops"}
    tuples = objectives["Tuple mutability"]
    assert tuples["progress"] == {"status": "mastered", "mastered": 1, "total": 1}
    assert tuples["open_misconception_count"] == 1
    assert tuples["trend"] == "regression"
    assert tuples["evidence_link"].startswith("mira://evidence?conv_id=bob-2")


async def test_the_headline_counts_flagged_students_and_the_never_assessed(service, seeded):
    headline = (await service.get_overview(at=AT))["headline"]
    # bob, erin, frank, carol.
    assert headline["students_needing_attention"] == 4
    assert headline["never_assessed_students"] == 1


async def test_scopes_to_a_module(service, seeded, course_repo):
    other = await course_repo.create_module(
        module_uid="m2", course_run_id=seeded["run"].id, slug="mod-2", title="Module 2", position=1
    )
    rows = _by_name(await service.get_needs_attention(module_id=other.id, at=AT))
    assert all(row["struggling_count"] == 0 and row["open_misconception_count"] == 0 for row in rows.values())
    assert all(row["progress"]["total"] == 0 for row in rows.values())
