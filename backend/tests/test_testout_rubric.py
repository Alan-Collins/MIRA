"""The test-out rubric assembles only the items that currently block an objective's
mastery: unmastered visible criteria plus open misconceptions linked to the
objective. When nothing blocks mastery it falls back to the full visible rubric and
flags the bug."""

from __future__ import annotations

from pathlib import Path

import aiosqlite
import pytest

from mira.learning.testout_rubric import build_testout_rubric
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.sqlite import SCHEMA_PATH

USER = "1"


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "test.sqlite") as db:
        await db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        yield db


async def _seed_objective(conn):
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run-r", template_id=None, slug="r-run", title="R Run"
    )
    objective = await course_repo.create_objective(
        objective_uid="obj-x", course_run_id=run.id, module_id=None,
        slug="lists", label="Lists",
    )
    return course_repo, run.id, objective


async def test_rubric_excludes_mastered_and_includes_misconception(conn) -> None:
    course_repo, run_id, objective = await _seed_objective(conn)
    evidence_repo = EvidenceRepository(conn)
    a = await course_repo.create_criterion(objective.id, position=0, label="A")
    b = await course_repo.create_criterion(objective.id, position=1, label="B")
    c = await course_repo.create_criterion(objective.id, position=2, label="C")
    # A is already mastered; B/C are not.
    await evidence_repo.upsert_criterion_state(
        user_id=USER, course_run_id=run_id, objective_id=objective.id,
        criterion_id=a.id, current_status="mastered", trend="stable",
        latest_evidence_event_id=None,
    )
    await evidence_repo.append_event(
        event_uid="mc-1", user_id=USER, course_run_id=run_id,
        objective_id=objective.id, exercise_id=None, conv_id="c0", session_id="s0",
        status="misconception", evidence_kind="student_statement",
        evidence_excerpt="lists can't change", interpretation="Thinks lists are immutable.",
        confidence="high",
    )

    rubric = await build_testout_rubric(
        user_id=USER, objective=objective,
        course_repo=course_repo, evidence_repo=evidence_repo,
    )

    assert [crit.label for crit in rubric.criteria] == ["B", "C"]
    assert [m.interpretation for m in rubric.misconceptions] == ["Thinks lists are immutable."]
    assert rubric.fell_back is False
    assert b.id and c.id  # sanity


async def test_rubric_excludes_resolved_misconception(conn) -> None:
    """A misconception cleared by a resolution event no longer blocks the test-out."""
    course_repo, run_id, objective = await _seed_objective(conn)
    evidence_repo = EvidenceRepository(conn)
    a = await course_repo.create_criterion(objective.id, position=0, label="A")
    await evidence_repo.upsert_criterion_state(
        user_id=USER, course_run_id=run_id, objective_id=objective.id,
        criterion_id=a.id, current_status="mastered", trend="stable",
        latest_evidence_event_id=None,
    )
    await evidence_repo.append_event(
        event_uid="mc-1", user_id=USER, course_run_id=run_id,
        objective_id=objective.id, exercise_id=None, conv_id="c0", session_id="s0",
        status="misconception", evidence_kind="student_statement",
        evidence_excerpt="x", interpretation="Thinks lists are immutable.", confidence="high",
    )
    await evidence_repo.append_event(
        event_uid="res-1", user_id=USER, course_run_id=run_id,
        objective_id=objective.id, exercise_id=None, conv_id="c1", session_id="s1",
        status="misconception_resolved", evidence_kind="student_statement",
        evidence_excerpt="lists are mutable", interpretation="Now correct.",
        confidence="high", resolves_event_uid="mc-1",
    )

    rubric = await build_testout_rubric(
        user_id=USER, objective=objective,
        course_repo=course_repo, evidence_repo=evidence_repo,
    )

    # Only the resolved misconception was open; with it cleared and the sole
    # criterion mastered, nothing blocks mastery -> fall back + flag.
    assert rubric.misconceptions == []
    assert rubric.fell_back is True


async def test_rubric_includes_all_unmastered_criteria(conn) -> None:
    course_repo, run_id, objective = await _seed_objective(conn)
    evidence_repo = EvidenceRepository(conn)
    await course_repo.create_criterion(objective.id, position=0, label="First")
    await course_repo.create_criterion(objective.id, position=1, label="Second")

    rubric = await build_testout_rubric(
        user_id=USER, objective=objective,
        course_repo=course_repo, evidence_repo=evidence_repo,
    )

    # Every unmastered criterion is assessed (the visible_to_persona filter was removed).
    assert [crit.label for crit in rubric.criteria] == ["First", "Second"]
    assert rubric.fell_back is False


async def test_rubric_falls_back_when_nothing_blocks_mastery(conn) -> None:
    course_repo, run_id, objective = await _seed_objective(conn)
    evidence_repo = EvidenceRepository(conn)
    a = await course_repo.create_criterion(objective.id, position=0, label="A")
    await evidence_repo.upsert_criterion_state(
        user_id=USER, course_run_id=run_id, objective_id=objective.id,
        criterion_id=a.id, current_status="mastered", trend="stable",
        latest_evidence_event_id=None,
    )

    rubric = await build_testout_rubric(
        user_id=USER, objective=objective,
        course_repo=course_repo, evidence_repo=evidence_repo,
    )

    assert [crit.label for crit in rubric.criteria] == ["A"]
    assert rubric.misconceptions == []
    assert rubric.fell_back is True
