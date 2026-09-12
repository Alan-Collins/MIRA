"""Aggregate reporting rows carry the students behind each count.

A tally over many students used to ship one ``evidence_link``, picked by row
order out of the state query and never revisited — so "Evidence" on a row
reading "12 students, 7 mastered" opened one arbitrary transcript. Counts are
claims about a named set, so each count now ships that set, and the UI hangs
the drill-down off the number rather than the row.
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
    """Three students on one objective: alice mastered, bob has a misconception,
    carol is partial. Each has a session and an event, so each has a transcript."""
    run = await course_repo.create_run(run_uid="run-1", template_id=None, slug="cs1", title="CS1")
    module = await course_repo.create_module(
        module_uid="m1", course_run_id=run.id, slug="mod-1", title="Module 1", position=0
    )
    objective = await course_repo.create_objective(
        objective_uid="obj-a", course_run_id=run.id, module_id=module.id,
        slug="tuple-mutability", label="Tuple mutability",
    )
    criterion = await course_repo.create_criterion(
        objective.id, position=0, label="explains immutability"
    )

    events = {}
    for user_id, status in (("1", "mastered"), ("2", "misconception"), ("3", "partial")):
        conv_id = f"conv-{user_id}"
        await sqlite_repo.ensure_session(conv_id, kind="student", user_id=user_id)
        event = await evidence_repo.append_event(
            event_uid=f"ev-{user_id}",
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective.id,
            exercise_id=None,
            conv_id=conv_id,
            session_id=None,
            status=status,
            evidence_kind="explanation",
            evidence_excerpt=f"excerpt {user_id}",
            interpretation=f"interpretation {user_id}",
            confidence="high",
        )
        events[user_id] = event
        await evidence_repo.upsert_objective_state(
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective.id,
            current_status=status,
            trend="stable",
            latest_evidence_event_id=event.id,
        )
        await evidence_repo.upsert_criterion_state(
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective.id,
            criterion_id=criterion.id,
            current_status=status,
            trend="stable",
            latest_evidence_event_id=event.id,
        )
    return {"run": run, "objective": objective, "criterion": criterion, "events": events}


def _names(roster) -> list[str]:
    return sorted(entry["username"] for entry in roster)


async def test_distribution_row_lists_the_students_behind_each_count(service, seeded):
    overview = await service.get_overview()
    row = overview["objectives"]["mastery_distribution"][0]

    assert row["student_count"] == 3
    assert row["mastered_count"] == 1
    assert row["misconception_count"] == 1

    rosters = row["rosters"]
    assert _names(rosters["students"]) == ["alice", "bob", "carol"]
    assert _names(rosters["mastered"]) == ["alice"]
    assert _names(rosters["misconception"]) == ["bob"]
    assert _names(rosters["partial"]) == ["carol"]


async def test_every_roster_entry_carries_its_own_evidence_link(service, seeded):
    overview = await service.get_overview()
    row = overview["objectives"]["mastery_distribution"][0]

    entry = row["rosters"]["mastered"][0]
    assert entry["username"] == "alice"
    assert entry["evidence_link"] == "mira://evidence?conv_id=conv-1&user_id=1&tab=transcript"
    # Progress is what makes a roster readable once it is more than a name list.
    assert entry["detail"] == "1 of 1 criteria mastered"


async def test_the_row_no_longer_ships_one_arbitrary_evidence_link(service, seeded):
    """The bug this replaces: `setdefault` froze the link to whichever student
    the state query happened to yield first, then never revisited it."""
    overview = await service.get_overview()
    row = overview["objectives"]["mastery_distribution"][0]
    assert "evidence_link" not in row


async def test_misconception_frequency_lists_events_open_and_students(service, seeded):
    overview = await service.get_overview()
    row = overview["objectives"]["misconception_frequency"][0]

    rosters = row["rosters"]
    assert _names(rosters["students"]) == ["bob"]
    assert _names(rosters["events"]) == ["bob"]
    assert _names(rosters["open"]) == ["bob"]
    assert rosters["resolved"] == []
    assert "evidence_link" not in row


async def test_mastery_grid_cells_carry_their_students(service, seeded):
    grid = await service.get_mastery_grid()
    objective = grid["modules"][0]["objectives"][0]

    assert objective["counts"]["mastered"] == 1
    assert _names(objective["rosters"]["mastered"]) == ["alice"]
    assert _names(objective["rosters"]["misconception"]) == ["bob"]

    criterion = objective["criteria"][0]
    assert _names(criterion["rosters"]["partial"]) == ["carol"]
    assert _names(criterion["rosters"]["students"]) == ["alice", "bob", "carol"]


async def test_rosters_are_named_for_display_not_by_raw_id(service, seeded):
    """Every other reporting table shows a preferred name or username; a roster
    that showed `3` would be the only place a manager meets a raw row id."""
    overview = await service.get_overview()
    entry = overview["objectives"]["mastery_distribution"][0]["rosters"]["students"][0]
    assert set(entry) >= {"user_id", "username", "preferred_name", "detail", "evidence_link"}



@pytest.fixture
async def seeded_exercise(
    sqlite_repo: SqliteRepository,
    course_repo: CourseRepository,
    evidence_repo: EvidenceRepository,
    seeded,
):
    """The same three students against an exercise targeting the objective.

    Alice and bob both completed it; alice demonstrated the criterion fully, bob
    partially. Both ran the hidden tests and passed. Carol's mastery evidence came with a popup's help, which
    is what the assisted-share row counts."""
    run, objective = seeded["run"], seeded["objective"]
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    exercise = await exercise_repo.create(
        kind="python",
        title="Tuple Sorter",
        course_run_id=run.id,
        objective_ids_json=json.dumps([objective.slug]),
    )

    for user_id in ("1", "2"):
        await evidence_repo.append_event(
            event_uid=f"ev-complete-{user_id}",
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective.id,
            criterion_id=seeded["criterion"].id,
            exercise_id=exercise.id,
            conv_id=f"conv-{user_id}",
            session_id=None,
            status="mastered" if user_id == "1" else "partial",
            evidence_kind="task_completion",
            evidence_excerpt="finished",
            interpretation="finished the exercise",
            confidence="high",
            source_json={"exercise_outcome": {"status": "completed"}},
        )
        await evidence_repo.create_hidden_test_run(
            run_uid=f"htr-{user_id}",
            conv_id=f"conv-{user_id}",
            exercise_id=exercise.id,
            user_id=user_id,
            code_snapshot="print(1)",
            test_code="assert True",
            exit_code=0,
            status="passed",
        )

    # Carol's mastery leaned on a popup — the assisted share this objective carries.
    await evidence_repo.append_event(
        event_uid="ev-carol-assisted",
        user_id="3",
        course_run_id=run.id,
        objective_id=objective.id,
        exercise_id=exercise.id,
        conv_id="conv-3",
        session_id=None,
        status="mastered",
        evidence_kind="explanation",
        evidence_excerpt="restated it",
        interpretation="restated the explanation just given",
        confidence="medium",
        source_json={"assistance_context": "mentor_popup"},
    )
    return {**seeded, "exercise": exercise}


async def test_the_funnel_row_carries_the_students_behind_each_learning_count(
    service, seeded_exercise
):
    engagement = await service.get_engagement()
    row = next(
        row for row in engagement["funnel"]
        if row["exercise_id"] == seeded_exercise["exercise"].id
    )

    assert row["completed_count"] == 2
    rosters = row["rosters"]
    assert _names(rosters["completed"]) == ["alice", "bob"]
    assert _names(rosters["demonstrated_all"]) == ["alice"]
    assert _names(rosters["demonstrated_some"]) == ["bob"]
    assert all(entry["evidence_link"] for entry in rosters["completed"])
    assert "evidence_link" not in row


async def test_hidden_tests_passed_with_nothing_shown_name_the_students(
    service, seeded_exercise, evidence_repo
):
    await evidence_repo.create_hidden_test_run(
        run_uid="htr-3", conv_id="conv-3", exercise_id=seeded_exercise["exercise"].id,
        user_id="3", code_snapshot="print(1)", test_code="assert True", exit_code=0,
        status="passed",
    )
    row = next(
        row for row in (await service.get_engagement())["funnel"]
        if row["exercise_id"] == seeded_exercise["exercise"].id
    )
    assert row["tests_passed_count"] == 3
    # Carol's only evidence carries no criterion: the tests and the criteria disagree.
    assert _names(row["rosters"]["passed_without_demonstration"]) == ["carol"]


async def test_criterion_bottlenecks_carry_the_students_behind_each_outcome(service, seeded_exercise):
    authoring = await service.get_authoring_insights()
    row = authoring["criterion_bottlenecks"][0]

    assert _names(row["rosters"]["mastered"]) == ["alice"]
    assert _names(row["rosters"]["partial"]) == ["bob"]
    # Carol's only evidence on the exercise names no criterion.
    assert _names(row["rosters"]["none"]) == ["carol"]
    assert _names(row["rosters"]["students"]) == ["alice", "bob", "carol"]


async def test_assisted_share_by_objective_counts_students_not_events(service, seeded_exercise):
    """Alice has two mastery events and carol one assisted one; the extractor
    writing more items for alice must not halve the share."""
    assisted = await service.get_assisted_mastery()
    row = assisted["by_objective"][0]

    assert row["mastery_student_count"] == 2
    assert row["assisted_student_count"] == 1
    assert row["assisted_share"] == 0.5
    rosters = row["rosters"]
    assert _names(rosters["mastery_students"]) == ["alice", "carol"]
    assert _names(rosters["assisted_students"]) == ["carol"]
    assert "evidence_link" not in row


@pytest.fixture
async def regressed(sqlite_repo, course_repo, evidence_repo, seeded):
    """Bob's and carol's tuple mastery came apart: each earned it in one session
    and contradicted it with high confidence in a later one. A single regression
    is noise; a cluster on one objective says the exercise does not make it stick."""
    run, objective = seeded["run"], seeded["objective"]
    # The seeded misconception and partial predate the story told here.
    await sqlite_repo._conn.execute(
        "UPDATE learning_evidence_events SET created_at = '2026-07-01T00:00:00+00:00'"
        " WHERE event_uid IN ('ev-2', 'ev-3')"
    )
    for user_id in ("2", "3"):
        for suffix, status, when in (
            ("earned", "mastered", "2026-08-01T00:00:00+00:00"),
            ("lost", "struggling", "2026-08-10T00:00:00+00:00"),
        ):
            conv_id = f"conv-{user_id}-{suffix}"
            await sqlite_repo.ensure_session(conv_id, kind="student", user_id=user_id)
            await evidence_repo.append_event(
                event_uid=f"ev-{user_id}-{suffix}",
                user_id=user_id,
                course_run_id=run.id,
                objective_id=objective.id,
                exercise_id=None,
                conv_id=conv_id,
                session_id=None,
                status=status,
                evidence_kind="explanation",
                evidence_excerpt=suffix,
                interpretation=suffix,
                confidence="high",
            )
            await sqlite_repo._conn.execute(
                "UPDATE learning_evidence_events SET created_at = ? WHERE event_uid = ?",
                (when, f"ev-{user_id}-{suffix}"),
            )
    await sqlite_repo._conn.commit()
    return seeded


async def test_regressions_are_ranked_by_objective(service, regressed):
    overview = await service.get_overview()
    rows = overview["objectives"]["regressions"]

    assert [row["objective_label"] for row in rows] == ["Tuple mutability"]
    assert rows[0]["regressed_count"] == 2


async def test_a_regression_row_carries_the_students_who_lost_it(service, regressed):
    row = (await service.get_overview())["objectives"]["regressions"][0]

    roster = row["rosters"]["sessions"]
    assert _names(roster) == ["bob", "bob", "carol", "carol"]
    # When it was held and when it came apart — the two dates that say whether
    # this is a real regression or the extractor contradicting itself.
    assert "2026-08-01" in roster[0]["detail"]
    assert "2026-08-10" in roster[1]["detail"]
    assert roster[0]["evidence_link"]


async def test_the_flat_per_student_regression_list_is_gone(service, regressed):
    """One row per student × objective asked a manager to intervene person by
    person. The cluster is what they can act on."""
    assert "regression_cases" not in (await service.get_overview())["objectives"]


async def test_the_overview_leads_with_the_numbers_worth_acting_on(service, seeded_exercise):
    """Overview used to be one duplicated table. It is the answer to "what is
    wrong right now", each figure pointing at the section that explains it."""
    headline = (await service.get_overview())["headline"]

    # Bob holds an open misconception; carol is only partway, which is not a flag.
    assert headline["students_needing_attention"] == 1
    assert headline["open_misconceptions"] == 1
    assert headline["exercises_mostly_none_demonstrated"] == 0
    assert headline["objectives_with_regressions"] == 0


async def test_the_headline_counts_students_nobody_has_assessed(service, seeded, sqlite_repo):
    from .conftest import seed_users

    # Eli never used MIRA, so is not counted; dana opened a session and has no evidence.
    await seed_users(sqlite_repo._conn, (9, "dana"), (10, "eli"))
    await sqlite_repo.ensure_session("conv-dana", kind="student", user_id="9")
    headline = (await service.get_overview())["headline"]
    assert headline["never_assessed_students"] == 1


async def test_the_headline_carries_the_hidden_test_alarm(service, seeded_exercise, evidence_repo):
    await evidence_repo.create_hidden_test_run(
        run_uid="htr-3", conv_id="conv-3", exercise_id=seeded_exercise["exercise"].id,
        user_id="3", code_snapshot="print(1)", test_code="assert True", exit_code=0,
        status="passed",
    )
    headline = (await service.get_overview())["headline"]
    assert headline["hidden_tests_passed_without_demonstration"] == 1


@pytest.fixture
async def believed(sqlite_repo, course_repo, evidence_repo, seeded):
    """Two students hold the same wrong belief, in the same words, and a third
    holds a different one. Bob's is later resolved."""
    run, objective = seeded["run"], seeded["objective"]
    same = "thinks a tuple can be modified in place"
    for user_id, text in (("1", same), ("3", same), ("2", "thinks tuples and lists are the same type")):
        await evidence_repo.append_event(
            event_uid=f"ev-belief-{user_id}",
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective.id,
            exercise_id=None,
            conv_id=f"conv-{user_id}",
            session_id=None,
            status="misconception",
            evidence_kind="explanation",
            evidence_excerpt="said so",
            interpretation=text,
            confidence="high",
        )
    await evidence_repo.append_event(
        event_uid="ev-belief-resolved",
        user_id="2",
        course_run_id=run.id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id="conv-2",
        session_id=None,
        status="mastered",
        evidence_kind="explanation",
        evidence_excerpt="corrected",
        interpretation="now distinguishes them",
        confidence="high",
        resolves_event_uid="ev-belief-2",
    )
    return seeded


def _statement(payload, text):
    return next(
        row
        for row in payload["objectives"]["misconception_statements"]
        if row["interpretation"] == text
    )


async def test_the_page_says_what_students_actually_believe(service, believed):
    """Reporting counted misconceptions and never showed one. A tally of nine
    cannot change a lecture; the sentences can."""
    rows = (await service.get_overview())["objectives"]["misconception_statements"]
    assert "thinks a tuple can be modified in place" in [row["interpretation"] for row in rows]


async def test_the_same_belief_held_twice_is_one_row(service, believed):
    row = _statement(await service.get_overview(), "thinks a tuple can be modified in place")

    assert row["student_count"] == 2
    assert row["occurrence_count"] == 2
    assert _names(row["rosters"]["students"]) == ["alice", "carol"]


async def test_a_resolved_belief_is_marked_rather_than_dropped(service, believed):
    """What a cohort got wrong and then fixed is a different fact from what it
    still believes, and both are worth seeing."""
    row = _statement(await service.get_overview(), "thinks tuples and lists are the same type")
    assert row["open_count"] == 0
    assert row["occurrence_count"] == 1


async def test_statements_are_ranked_by_how_many_students_hold_them(service, believed):
    rows = (await service.get_overview())["objectives"]["misconception_statements"]
    counts = [row["student_count"] for row in rows]
    assert counts == sorted(counts, reverse=True)


async def test_a_statement_names_the_objective_it_belongs_to(service, believed):
    row = _statement(await service.get_overview(), "thinks a tuple can be modified in place")
    assert row["objective_label"] == "Tuple mutability"


async def test_wording_that_differs_only_in_case_and_spacing_still_groups(
    service, believed, evidence_repo, seeded
):
    await evidence_repo.append_event(
        event_uid="ev-belief-shouty",
        user_id="2",
        course_run_id=seeded["run"].id,
        objective_id=seeded["objective"].id,
        exercise_id=None,
        conv_id="conv-2",
        session_id=None,
        status="misconception",
        evidence_kind="explanation",
        evidence_excerpt="said so",
        interpretation="Thinks a tuple can be modified  in place.",
        confidence="high",
    )
    row = _statement(await service.get_overview(), "thinks a tuple can be modified in place")
    assert row["student_count"] == 3


@pytest.fixture
async def regressed_with_history(sqlite_repo, course_repo, evidence_repo, seeded):
    """Bob earned the objective in one session and lost it in a later one."""
    run, objective = seeded["run"], seeded["objective"]
    await sqlite_repo.ensure_session("conv-2-earned", kind="student", user_id="2")
    earned = await evidence_repo.append_event(
        event_uid="ev-2-earned",
        user_id="2",
        course_run_id=run.id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id="conv-2-earned",
        session_id=None,
        status="mastered",
        evidence_kind="explanation",
        evidence_excerpt="explained it cleanly",
        interpretation="had it",
        confidence="high",
    )
    await sqlite_repo._conn.execute(
        "UPDATE learning_evidence_events SET created_at = ? WHERE event_uid = ?",
        ("2026-08-01T00:00:00+00:00", "ev-2-earned"),
    )
    lost = await evidence_repo.append_event(
        event_uid="ev-2-lost",
        user_id="2",
        course_run_id=run.id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id="conv-2",
        session_id=None,
        status="struggling",
        evidence_kind="explanation",
        evidence_excerpt="contradicted it",
        interpretation="lost it",
        confidence="high",
    )
    await sqlite_repo._conn.commit()
    await evidence_repo.upsert_objective_state(
        user_id="2",
        course_run_id=run.id,
        objective_id=objective.id,
        current_status="struggling",
        trend="regression",
        latest_evidence_event_id=lost.id,
        mastered_at="2026-08-01T00:00:00Z",
        regressed_at="2026-08-10T00:00:00Z",
    )
    return {**seeded, "earned": earned, "lost": lost}


async def test_a_regression_pairs_the_session_that_earned_it_with_the_one_that_lost_it(
    service, regressed_with_history
):
    """Reading one transcript cannot tell a real regression from the extractor
    contradicting itself; the two side by side can."""
    row = (await service.get_overview())["objectives"]["regressions"][0]
    sessions = row["rosters"]["sessions"]

    assert [entry["detail"].split(" ")[0] for entry in sessions] == ["Earned", "Lost"]
    assert sessions[0]["evidence_link"].startswith("mira://evidence?conv_id=conv-2-earned")
    assert sessions[1]["evidence_link"].startswith("mira://evidence?conv_id=conv-2")


async def test_the_pair_stays_together_per_student(service, regressed):
    """Two students regressing produce two pairs, not two blocks — paging goes
    earned, lost, earned, lost."""
    row = (await service.get_overview())["objectives"]["regressions"][0]
    names = [entry["username"] for entry in row["rosters"]["sessions"]]
    details = [entry["detail"].split(" ")[0] for entry in row["rosters"]["sessions"]]

    assert names == ["bob", "bob", "carol", "carol"]
    assert details == ["Earned", "Lost", "Earned", "Lost"]


async def test_a_contradiction_with_no_earlier_mastery_is_not_a_regression(service, seeded):
    """Bob's misconception is not a loss of anything he held."""
    assert (await service.get_overview())["objectives"]["regressions"] == []


async def test_the_count_still_counts_students_not_sessions(service, regressed_with_history):
    row = (await service.get_overview())["objectives"]["regressions"][0]
    assert row["regressed_count"] == 1
    assert len(row["rosters"]["sessions"]) == 2
