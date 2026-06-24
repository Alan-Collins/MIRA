"""The assessor's injected objective block lists only the criteria that still block
mastery (unmastered + visible), plus active linked misconceptions to probe."""

from __future__ import annotations

from pathlib import Path

import aiosqlite
import pytest

from mira.orchestration.handlers.assessor import _objective_block
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.sqlite import SCHEMA_PATH

USER = "1"


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "test.sqlite") as db:
        await db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        yield db


async def _seed(conn):
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run-b", template_id=None, slug="b-run", title="B Run"
    )
    objective = await course_repo.create_objective(
        objective_uid="obj-b", course_run_id=run.id, module_id=None,
        slug="lists", label="Lists",
    )
    return course_repo, run.id, objective


async def test_block_excludes_mastered_includes_unmastered_and_misconception(conn) -> None:
    course_repo, run_id, objective = await _seed(conn)
    evidence_repo = EvidenceRepository(conn)
    mastered = await course_repo.create_criterion(
        objective.id, position=0, label="Append elements"
    )
    await course_repo.create_criterion(objective.id, position=1, label="Slice ranges")
    await course_repo.create_criterion(
        objective.id, position=2, label="Private hidden check", visible_to_persona=False
    )
    await evidence_repo.upsert_criterion_state(
        user_id=USER, course_run_id=run_id, objective_id=objective.id,
        criterion_id=mastered.id, current_status="mastered", trend="stable",
        latest_evidence_event_id=None,
    )
    await evidence_repo.append_event(
        event_uid="mc-1", user_id=USER, course_run_id=run_id,
        objective_id=objective.id, exercise_id=None, conv_id="c0", session_id="s0",
        status="misconception", evidence_kind="student_statement",
        evidence_excerpt="lists can't change",
        interpretation="Believes lists are immutable.", confidence="high",
    )

    block = await _objective_block(
        objective=objective, user_id=USER,
        course_repo=course_repo, evidence_repo=evidence_repo,
    )

    assert "Slice ranges" in block          # unmastered visible criterion
    assert "Append elements" not in block    # already mastered -> excluded
    assert "Private hidden check" not in block  # hidden from persona
    assert "Believes lists are immutable." in block  # misconception to probe
