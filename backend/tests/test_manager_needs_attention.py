"""The triage view: which students are in trouble across the board.

A manager does not intervene per student per objective — the mentor persona is
what steers a student toward specific work. The one exception is a student
failing broadly, and assembling that from six tables in four sections was the
only way to see it. This endpoint is that one view.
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
    """Bob is in trouble on two objectives and holds an open misconception.
    Alice has mastered one and is partial on another. Carol has never been
    assessed at all."""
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

    async def _record(user_id, objective, status, *, trend="stable", capped=False, context=None):
        conv_id = f"conv-{user_id}-{objective.slug}"
        await sqlite_repo.ensure_session(conv_id, kind="student", user_id=user_id)
        event = await evidence_repo.append_event(
            event_uid=f"ev-{user_id}-{objective.slug}",
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective.id,
            exercise_id=None,
            conv_id=conv_id,
            session_id=None,
            status=status,
            evidence_kind="explanation",
            evidence_excerpt="excerpt",
            interpretation=f"{status} on {objective.slug}",
            confidence="high",
            source_json={"assistance_context": context} if context else None,
        )
        await evidence_repo.upsert_objective_state(
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective.id,
            current_status=status,
            trend=trend,
            latest_evidence_event_id=event.id,
            pending_unassisted=capped,
        )
        return event

    await _record("1", tuples, "mastered")
    await _record("1", loops, "partial")
    await _record("2", tuples, "misconception")
    await _record("2", loops, "struggling", trend="regression", capped=True, context="mentor_popup")
    return {"run": run, "tuples": tuples, "loops": loops}


def _by_name(payload) -> dict:
    return {row["username"]: row for row in payload["students"]}


async def test_ranks_the_student_in_the_most_trouble_first(service, seeded):
    payload = await service.get_needs_attention()
    assert [row["username"] for row in payload["students"]][0] == "bob"


async def test_counts_every_signal_a_manager_would_have_had_to_assemble(service, seeded):
    rows = _by_name(await service.get_needs_attention())
    bob = rows["bob"]

    assert bob["at_risk_count"] == 2
    assert bob["open_misconception_count"] == 1
    assert bob["regression_count"] == 1
    assert bob["capped_count"] == 1
    assert bob["popup_count"] == 1
    assert bob["mastered_count"] == 0


async def test_lists_the_objectives_behind_the_counts_with_their_transcripts(service, seeded):
    rows = _by_name(await service.get_needs_attention())
    objectives = {row["objective_label"]: row for row in rows["bob"]["objectives"]}

    assert set(objectives) == {"Tuple mutability", "Loops"}
    assert objectives["Tuple mutability"]["current_status"] == "misconception"
    assert objectives["Tuple mutability"]["evidence_link"] == (
        "mira://evidence?conv_id=conv-2-tuple-mutability&user_id=2&tab=transcript"
    )


async def test_a_student_who_is_mostly_fine_still_appears_for_what_is_wrong(service, seeded):
    """Alice is partial on one objective — one at-risk row, not a crisis. She
    belongs on the list, below bob, rather than being hidden until she fails."""
    rows = _by_name(await service.get_needs_attention())
    assert rows["alice"]["at_risk_count"] == 1
    assert rows["alice"]["mastered_count"] == 1


async def test_a_student_with_no_evidence_at_all_is_the_loudest_silence(service, seeded):
    """Carol has no state anywhere. Every other table drops her, which makes
    "never engaged" the one failure mode reporting cannot show."""
    rows = _by_name(await service.get_needs_attention())
    assert rows["carol"]["never_assessed"] is True
    assert rows["carol"]["at_risk_count"] == 0


async def test_managers_are_not_students(service, seeded):
    rows = _by_name(await service.get_needs_attention())
    assert "admin" not in rows


async def test_scopes_to_a_module(service, seeded, course_repo):
    other = await course_repo.create_module(
        module_uid="m2", course_run_id=seeded["run"].id, slug="mod-2", title="Module 2", position=1
    )
    payload = await service.get_needs_attention(module_id=other.id)
    rows = _by_name(payload)
    # Nobody has an objective in that module, so nobody has anything at risk in it.
    assert all(row["at_risk_count"] == 0 for row in rows.values())
