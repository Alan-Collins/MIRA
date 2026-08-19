"""The funnel and completion-vs-mastery, merged into one per-exercise table.

Both were keyed by exercise and sat in different sections: one held eligibility,
starting, finishing and time-on-task, the other completion, mastery and popup
use. Reading either alone answered half of "how is this exercise going".

The two "done" columns are *not* the same fact and are named apart on purpose.
`marked_done_count` is the student's own `user_exercise_state`; `completed_count`
is the extraction pipeline's verdict on the transcript. A gap between them is
itself worth seeing.
"""

from __future__ import annotations

import json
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


@pytest.fixture
async def seeded(
    sqlite_repo: SqliteRepository,
    course_repo: CourseRepository,
    evidence_repo: EvidenceRepository,
):
    """One exercise targeting one objective. Alice and bob both completed it by
    the pipeline's reckoning; only alice mastered the objective."""
    run = await course_repo.create_run(run_uid="run-1", template_id=None, slug="cs1", title="CS1")
    module = await course_repo.create_module(
        module_uid="m1", course_run_id=run.id, slug="mod-1", title="Module 1", position=0
    )
    objective = await course_repo.create_objective(
        objective_uid="obj-a", course_run_id=run.id, module_id=module.id,
        slug="tuple-mutability", label="Tuple mutability",
    )
    exercise = await ExerciseRepository(sqlite_repo._conn).create(
        kind="python",
        title="Tuple Sorter",
        course_run_id=run.id,
        module_id=module.id,
        objective_ids_json=json.dumps([objective.slug]),
    )

    for user_id, status in (("1", "mastered"), ("2", "partial")):
        conv_id = f"conv-{user_id}"
        await sqlite_repo.ensure_session(conv_id, kind="student", user_id=user_id)
        await sqlite_repo.set_session_exercise(conv_id, exercise.id)
        event = await evidence_repo.append_event(
            event_uid=f"ev-{user_id}",
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective.id,
            exercise_id=exercise.id,
            conv_id=conv_id,
            session_id=None,
            status=status,
            evidence_kind="task_completion",
            evidence_excerpt="finished",
            interpretation="finished the exercise",
            confidence="high",
            source_json={"exercise_outcome": {"status": "completed"}},
        )
        await evidence_repo.upsert_objective_state(
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective.id,
            current_status=status,
            trend="stable",
            latest_evidence_event_id=event.id,
        )
    return {"run": run, "objective": objective, "exercise": exercise}


def _row(payload, exercise_id):
    return next(row for row in payload["funnel"] if row["exercise_id"] == exercise_id)


async def test_the_funnel_row_carries_completion_and_mastery(service, seeded):
    payload = await service.get_engagement()
    row = _row(payload, seeded["exercise"].id)

    assert row["started_count"] == 2
    assert row["completed_count"] == 2
    assert row["mastered_student_count"] == 1
    assert row["completed_without_mastery_count"] == 1


async def test_the_students_behind_each_of_those_counts_travel_with_it(service, seeded):
    payload = await service.get_engagement()
    row = _row(payload, seeded["exercise"].id)

    rosters = row["rosters"]
    assert sorted(e["username"] for e in rosters["completed"]) == ["alice", "bob"]
    assert [e["username"] for e in rosters["mastered"]] == ["alice"]
    assert [e["username"] for e in rosters["without_mastery"]] == ["bob"]


async def test_the_students_own_done_flag_is_reported_apart_from_the_pipelines(service, seeded):
    """Nobody marked the exercise done in the UI, but the extractor judged both
    transcripts complete. One table showing both is the point of the merge."""
    payload = await service.get_engagement()
    row = _row(payload, seeded["exercise"].id)

    assert row["marked_done_count"] == 0
    assert row["completed_count"] == 2
    assert "finished_count" not in row


async def test_an_exercise_nobody_finished_still_gets_a_row(service, seeded, sqlite_repo):
    """The funnel is the list of exercises; completion data only ever added
    columns to it. An exercise with no completions reads as zeroes, not absence."""
    other = await ExerciseRepository(sqlite_repo._conn).create(
        kind="python", title="Untouched", course_run_id=seeded["run"].id
    )
    payload = await service.get_engagement()
    row = _row(payload, other.id)

    assert row["completed_count"] == 0
    assert row["mastered_student_count"] == 0
    assert row["rosters"]["completed"] == []


async def test_the_overview_no_longer_carries_its_own_copy(service, seeded):
    overview = await service.get_overview()
    assert "exercise_completion_vs_mastery" not in overview["objectives"]


async def test_retries_and_unfinished_sessions_roll_up_to_the_exercise(
    service, seeded, sqlite_repo
):
    """One student retrying is the mentor's business; *many* students retrying
    the same exercise means it does not close out cleanly, which is the
    manager's. The exercise is the unit of decision, the sessions the evidence."""
    exercise_id = seeded["exercise"].id
    for conv_id in ("conv-1-again", "conv-1-third"):
        await sqlite_repo.ensure_session(conv_id, kind="student", user_id="1")
        await sqlite_repo.set_session_exercise(conv_id, exercise_id)

    row = _row(await service.get_engagement(), exercise_id)

    assert row["retried_count"] == 1
    assert [e["username"] for e in row["rosters"]["retried"]] == ["alice"]
    assert row["rosters"]["retried"][0]["detail"] == "3 attempts"


async def test_unfinished_sessions_are_listed_shallowest_first_within_the_exercise(
    service, seeded
):
    row = _row(await service.get_engagement(), seeded["exercise"].id)

    # Neither student marked the exercise done, so both sessions are unfinished.
    assert row["unfinished_count"] == 2
    turns = [entry["detail"] for entry in row["rosters"]["unfinished"]]
    assert all("turn" in detail for detail in turns)
    assert all(entry["evidence_link"] for entry in row["rosters"]["unfinished"])


async def test_the_standalone_engagement_tables_are_gone(service, seeded):
    payload = await service.get_engagement()
    assert "repeat_attempts" not in payload
    assert "abandoned" not in payload


async def test_triage_still_counts_a_students_unfinished_sessions(service, seeded):
    """`needs_attention` read the abandoned list; it reads the per-exercise
    roster now, and must not have lost the count on the way."""
    rows = {row["username"]: row for row in (await service.get_needs_attention())["students"]}
    assert rows["alice"]["abandoned_count"] == 1
    assert rows["bob"]["abandoned_count"] == 1
