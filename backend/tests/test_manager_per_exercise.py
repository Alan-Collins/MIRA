"""The per-exercise table: whether an exercise is working.

The unit is the exercise, so its learning columns read **that exercise's own
evidence** — never the student's course-wide objective status, which an open
misconception anywhere overrides and which needs every criterion of an objective,
including ones this exercise never targets. That is how a student who
demonstrated the idea *and* surfaced a misconception in one session was reported
as "No mastery".

Every count is students unless named otherwise. The two "done" columns stay
apart on purpose: `marked_done_count` is the student's own flag,
`completed_count` the assessed verdict, computed by the same function as the
student's exercise card so the two surfaces cannot disagree.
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
from mira.storage.user_exercise_state_repository import UserExerciseStateRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(
        repo._conn, (1, "alice"), (2, "bob"), (3, "carol"), (4, "dave"), (5, "erin")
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
def exercise_repo(sqlite_repo: SqliteRepository) -> ExerciseRepository:
    return ExerciseRepository(sqlite_repo._conn)


@pytest.fixture
def state_repo(sqlite_repo: SqliteRepository) -> UserExerciseStateRepository:
    return UserExerciseStateRepository(sqlite_repo._conn)


@pytest.fixture
def service(sqlite_repo, evidence_repo, course_repo, exercise_repo) -> ManagerAnalyticsService:
    return ManagerAnalyticsService(
        repo=sqlite_repo,
        profile_repo=ProfileRepository(sqlite_repo._conn),
        evidence_repo=evidence_repo,
        exercise_repo=exercise_repo,
        course_repo=course_repo,
    )


_counter = {"n": 0}


def _uid() -> str:
    _counter["n"] += 1
    return f"ev-{_counter['n']}"


async def _session(repo, conv_id, user_id, exercise_id, *, topic_uid=None, turns=1, kind="student"):
    await repo.ensure_session(conv_id, kind=kind, user_id=str(user_id), topic_uid=topic_uid)
    if exercise_id is not None:
        await repo.set_session_exercise(conv_id, exercise_id)
    for n in range(turns):
        await repo.append_message(conv_id, "user", f"student turn {n}")
        await repo.append_message(conv_id, "assistant", f"persona turn {n}")


async def _evidence(evidence_repo, *, user_id, run, exercise, conv_id, status,
                    objective=None, criterion=None, source=None, interpretation="y"):
    return await evidence_repo.append_event(
        event_uid=_uid(),
        user_id=str(user_id),
        course_run_id=run.id,
        objective_id=objective.id if objective else None,
        criterion_id=criterion.id if criterion else None,
        exercise_id=exercise.id,
        conv_id=conv_id,
        session_id=None,
        status=status,
        evidence_kind="student_statement",
        evidence_excerpt="x",
        interpretation=interpretation,
        confidence="high",
        source_json=source or {},
    )


@pytest.fixture
async def seeded(sqlite_repo, course_repo, evidence_repo, exercise_repo, state_repo):
    """One exercise targeting an objective's two criteria, and a MIRA user who
    never opened it.

    - alice demonstrated both criteria **and** surfaced a misconception, in one
      session — the production case.
    - bob showed c1 partially; his c2 mastery came in a mentor popup.
    - carol only struggled, but marked the exercise done herself and passed the
      hidden tests.
    - dave has never used MIRA. erin uses it, but not this exercise.
    """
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
    exercise = await exercise_repo.create(
        kind="python", title="Flags", course_run_id=run.id, module_id=module.id,
        objective_ids_json=json.dumps([objective.slug]),
    )
    elsewhere = await exercise_repo.create(
        kind="python", title="Elsewhere", course_run_id=run.id, module_id=module.id,
        objective_ids_json=json.dumps([objective.slug]),
    )

    await _session(sqlite_repo, "conv-alice", 1, exercise.id, turns=2)
    for criterion in (c1, c2):
        await _evidence(evidence_repo, user_id=1, run=run, exercise=exercise, conv_id="conv-alice",
                        status="mastered", objective=objective, criterion=criterion)
    await _evidence(evidence_repo, user_id=1, run=run, exercise=exercise, conv_id="conv-alice",
                    status="misconception", objective=objective, criterion=c1,
                    interpretation="thinks long flags must be piped")

    await _session(sqlite_repo, "conv-bob", 2, exercise.id)
    await _session(sqlite_repo, "mentor-bob", 2, None, kind="mentor")
    await sqlite_repo._conn.execute(
        "UPDATE sessions SET parent_conv_id = 'conv-bob' WHERE conv_id = 'mentor-bob'"
    )
    await sqlite_repo._conn.commit()
    await _evidence(evidence_repo, user_id=2, run=run, exercise=exercise, conv_id="conv-bob",
                    status="partial", objective=objective, criterion=c1)
    await _evidence(evidence_repo, user_id=2, run=run, exercise=exercise, conv_id="conv-bob",
                    status="mastered", objective=objective, criterion=c2,
                    source={"assistance_context": "mentor_popup"})

    await _session(sqlite_repo, "conv-carol", 3, exercise.id, turns=3)
    await _evidence(evidence_repo, user_id=3, run=run, exercise=exercise, conv_id="conv-carol",
                    status="struggling", objective=objective, criterion=c1)
    await state_repo.set_status("3", exercise.id, status="finished")
    for user_id in ("1", "3"):
        await evidence_repo.create_hidden_test_run(
            run_uid=f"htr-{user_id}", conv_id=f"conv-{'alice' if user_id == '1' else 'carol'}",
            exercise_id=exercise.id, user_id=user_id, code_snapshot="print(1)",
            test_code="assert True", exit_code=0, status="passed",
        )

    await _session(sqlite_repo, "conv-erin", 5, elsewhere.id)

    return {
        "run": run, "module": module, "objective": objective, "c1": c1, "c2": c2,
        "exercise": exercise, "elsewhere": elsewhere,
    }


def _row(payload, exercise_id):
    return next(row for row in payload["funnel"] if row["exercise_id"] == exercise_id)


def _names(roster) -> list[str]:
    return sorted(entry["username"] for entry in roster)


async def _flags(service, seeded):
    return _row(await service.get_engagement(), seeded["exercise"].id)


# ── the production case ──────────────────────────────────────────────────────


async def test_mastery_and_a_misconception_in_one_session_count_in_both_columns(service, seeded):
    row = await _flags(service, seeded)

    assert row["demonstrated_all_count"] == 1
    assert row["misconception_count"] == 1
    assert _names(row["rosters"]["demonstrated_all"]) == ["alice"]
    assert _names(row["rosters"]["misconception"]) == ["alice"]
    # The roster says what the student believes, not just that they believe something.
    assert row["rosters"]["misconception"][0]["detail"].startswith("thinks long flags must be piped")


async def test_the_old_state_based_columns_are_gone(service, seeded):
    row = await _flags(service, seeded)
    for key in ("mastered_student_count", "completed_without_mastery_count",
                "retried_count", "unfinished_count", "never_started_count"):
        assert key not in row


# ── demonstrated all / some / none ───────────────────────────────────────────


async def test_the_learning_columns_partition_the_assessed_students(service, seeded):
    row = await _flags(service, seeded)

    assert row["assessed_count"] == 3
    assert row["demonstrated_some_count"] == 1
    assert row["demonstrated_none_count"] == 1
    assert (
        row["demonstrated_all_count"] + row["demonstrated_some_count"] + row["demonstrated_none_count"]
        == row["assessed_count"]
    )
    assert _names(row["rosters"]["demonstrated_some"]) == ["bob"]
    assert _names(row["rosters"]["demonstrated_none"]) == ["carol"]


async def test_mastery_shown_with_mentor_help_is_some_and_the_help_is_its_own_column(service, seeded):
    row = await _flags(service, seeded)
    assert "bob" in _names(row["rosters"]["demonstrated_some"])
    assert row["mentor_help_count"] == 1
    assert _names(row["rosters"]["mentor_help"]) == ["bob"]


async def test_best_status_across_sessions_counts_not_the_latest(service, seeded, sqlite_repo, evidence_repo):
    """A later session that never reaches the criteria does not erase the one
    that demonstrated them."""
    await _session(sqlite_repo, "conv-alice-2", 1, seeded["exercise"].id)
    for criterion in (seeded["c1"], seeded["c2"]):
        await _evidence(evidence_repo, user_id=1, run=seeded["run"], exercise=seeded["exercise"],
                        conv_id="conv-alice-2", status="not_observed",
                        objective=seeded["objective"], criterion=criterion)
    row = await _flags(service, seeded)
    assert _names(row["rosters"]["demonstrated_all"]) == ["alice"]


async def test_mastery_of_the_objective_elsewhere_does_not_count_here(service, seeded, sqlite_repo, evidence_repo):
    await _session(sqlite_repo, "conv-carol-elsewhere", 3, seeded["elsewhere"].id)
    for criterion in (seeded["c1"], seeded["c2"]):
        await _evidence(evidence_repo, user_id=3, run=seeded["run"], exercise=seeded["elsewhere"],
                        conv_id="conv-carol-elsewhere", status="mastered",
                        objective=seeded["objective"], criterion=criterion)
    row = await _flags(service, seeded)
    assert _names(row["rosters"]["demonstrated_none"]) == ["carol"]


# ── criterion drill-down ─────────────────────────────────────────────────────


async def test_the_row_carries_its_criterion_breakdown(service, seeded):
    row = await _flags(service, seeded)
    criteria = {c["criterion_id"]: c for c in row["criteria"]}

    assert [c["criterion_label"] for c in row["criteria"]] == ["short vs long flags", "flag equivalence"]
    c1 = criteria[seeded["c1"].id]["counts"]
    assert c1 == {"mastered": 1, "partial": 1, "struggling": 1, "not_observed": 0, "misconception": 1}
    c2 = criteria[seeded["c2"].id]["counts"]
    assert c2 == {"mastered": 1, "partial": 1, "struggling": 0, "not_observed": 1, "misconception": 0}
    assert _names(criteria[seeded["c1"].id]["rosters"]["struggling"]) == ["carol"]


# ── reach and progress ───────────────────────────────────────────────────────


async def test_not_started_counts_only_students_who_use_mira(service, seeded):
    """dave has never opened a session anywhere; counting him as having skipped
    this exercise measures who uses MIRA, not how the exercise is doing."""
    row = await _flags(service, seeded)
    assert row["eligible_count"] == 5
    assert row["started_count"] == 3
    assert row["not_started_count"] == 1
    assert _names(row["rosters"]["not_started"]) == ["erin"]


async def test_not_finished_is_students_neither_marked_done_nor_assessed_complete(service, seeded):
    row = await _flags(service, seeded)

    assert row["marked_done_count"] == 1  # carol
    assert row["completed_count"] == 1  # alice met every targeted criterion
    assert row["not_finished_count"] == 1
    assert _names(row["rosters"]["not_finished"]) == ["bob"]


async def test_hidden_tests_passed_with_nothing_demonstrated_is_flagged(service, seeded):
    row = await _flags(service, seeded)
    assert row["tests_passed_count"] == 2
    assert row["passed_without_demonstration_count"] == 1
    assert _names(row["rosters"]["passed_without_demonstration"]) == ["carol"]


async def test_turns_count_the_students_own_messages(service, seeded):
    row = await _flags(service, seeded)
    # alice 2, bob 1, carol 3 student messages; the persona's replies are not turns.
    assert row["median_turns"] == 2


async def test_an_exercise_nobody_opened_reads_as_zeroes(service, seeded, exercise_repo):
    other = await exercise_repo.create(kind="python", title="Untouched", course_run_id=seeded["run"].id)
    row = _row(await service.get_engagement(), other.id)
    assert row["completed_count"] == 0
    assert row["demonstrated_all_count"] == 0
    assert row["rosters"]["demonstrated_all"] == []
    assert row["criteria"] == []


# ── exercises the old query dropped ──────────────────────────────────────────


async def test_an_exercise_targeting_no_objective_still_reports_completion(
    service, seeded, sqlite_repo, evidence_repo, exercise_repo
):
    tested = await exercise_repo.create(
        kind="pair_coding", title="Tested", course_run_id=seeded["run"].id, hidden_tests="assert True",
    )
    await _session(sqlite_repo, "pair-tested", 1, tested.id)
    await _evidence(evidence_repo, user_id=1, run=seeded["run"], exercise=tested, conv_id="pair-tested",
                    status="not_observed", source={"exercise_outcome": {"status": "completed"}})
    row = _row(await service.get_engagement(), tested.id)

    assert row["completion_applicable"] is True
    assert row["completed_count"] == 1
    # Nothing to demonstrate against, which is not the same as nothing demonstrated.
    assert row["demonstration_applicable"] is False


async def test_completion_is_marked_inapplicable_where_nothing_defines_it(service, seeded, exercise_repo):
    bare = await exercise_repo.create(kind="python", title="Bare", course_run_id=seeded["run"].id)
    row = _row(await service.get_engagement(), bare.id)
    assert row["completion_applicable"] is False


# ── TA office hours ──────────────────────────────────────────────────────────


@pytest.fixture
async def office_hours(seeded, sqlite_repo, evidence_repo, exercise_repo, state_repo):
    """Two topics, one session each.

    - alice finished both topics and explained every expected answer.
    - bob restarted topic one, then answered "I don't know" to everything in
      both topics — which the pipeline calls complete.
    """
    topics = [
        {"uid": "t1", "title": "Flags", "question": "q", "answers": ["a"]},
        {"uid": "t2", "title": "Pipes", "question": "q", "answers": ["b"]},
    ]
    exercise = await exercise_repo.create(
        kind="ta_office_hours", title="What is a Bash command", course_run_id=seeded["run"].id,
        module_id=seeded["module"].id, ta_topics_json=json.dumps(topics),
    )

    async def _topic(user_id, conv_id, topic_uid, component_status):
        await _session(sqlite_repo, conv_id, user_id, exercise.id, topic_uid=topic_uid)
        await _evidence(
            evidence_repo, user_id=user_id, run=seeded["run"], exercise=exercise, conv_id=conv_id,
            status=component_status,
            source={
                "ta_topic_uid": topic_uid,
                "ta_topic_status": "complete",
                "expected_component": "the answer",
                "exercise_outcome": {"status": "completed"},
            },
        )

    await _topic(1, "oh-alice-t1", "t1", "addressed")
    await _topic(1, "oh-alice-t2", "t2", "addressed")
    await state_repo.set_status("1", exercise.id, status="finished", topic_uid="t1")
    await state_repo.set_status("1", exercise.id, status="finished", topic_uid="t2")

    await _session(sqlite_repo, "oh-bob-t1-first", 2, exercise.id, topic_uid="t1")
    await _topic(2, "oh-bob-t1", "t1", "not_known")
    await _topic(2, "oh-bob-t2", "t2", "not_known")
    return exercise


async def test_office_hours_marked_done_rolls_up_the_topic_rows(service, office_hours):
    """"I'm finished" is saved per topic. Reading only the parent row made this
    column zero for every office-hours exercise there has ever been."""
    row = _row(await service.get_engagement(), office_hours.id)
    assert row["marked_done_count"] == 1


async def test_office_hours_completion_matches_the_student_card(service, office_hours):
    """"I don't know" to every expected answer is not an assessed completion,
    whatever the pipeline's looser topic verdict says."""
    row = _row(await service.get_engagement(), office_hours.id)
    assert row["completed_count"] == 1
    assert _names(row["rosters"]["completed"]) == ["alice"]


async def test_office_hours_topics_are_not_restarts(service, office_hours):
    row = _row(await service.get_engagement(), office_hours.id)
    assert row["restarted_count"] == 1
    assert _names(row["rosters"]["restarted"]) == ["bob"]


async def test_office_hours_not_finished_counts_students_not_sessions(service, office_hours):
    row = _row(await service.get_engagement(), office_hours.id)
    assert row["not_finished_count"] == 1
    assert _names(row["rosters"]["not_finished"]) == ["bob"]


async def test_the_overview_no_longer_carries_its_own_copy(service, seeded):
    overview = await service.get_overview()
    assert "exercise_completion_vs_mastery" not in overview["objectives"]
    assert "hidden_test_results" not in overview["objectives"]
