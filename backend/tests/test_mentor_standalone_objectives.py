"""Objective loading for flagged mentor-standalone sessions in the Summarizer.

A mentor session has no exercise; when the mentor flags learning signal the
summarizer must assess against the student's active rubric, scoped to any
objective slugs the mentor named.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import aiosqlite
import pytest

from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SCHEMA_PATH
from mira.summarization.summarizer import Summarizer

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "mentor_obj.sqlite") as db:
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        await db.executescript(schema)
        await db.commit()
        yield db


def _make_summarizer(conn) -> Summarizer:
    from unittest.mock import AsyncMock

    return Summarizer(
        llm=AsyncMock(),
        profile_repo=ProfileRepository(conn),
        prompts_dir=PROMPTS_DIR,
        course_repo=CourseRepository(conn),
        evidence_repo=EvidenceRepository(conn),
    )


async def _seed_run_with_two_objectives(course_repo: CourseRepository):
    run = await course_repo.create_run(
        run_uid="run-1", template_id=None, slug="cs-1", title="CS"
    )
    await course_repo.create_objective(
        objective_uid="o1", course_run_id=run.id, module_id=None,
        slug="loops", label="Loops", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o2", course_run_id=run.id, module_id=None,
        slug="recursion", label="Recursion", status="approved",
    )
    return run


async def _give_student_evidence_in_run(evidence_repo: EvidenceRepository, run_id: int) -> None:
    """An evidence event ties the student to a course run (run resolution source)."""
    await evidence_repo.append_event(
        event_uid=uuid4().hex, user_id="42", course_run_id=run_id,
        objective_id=None, exercise_id=None, conv_id="prior", session_id="prior",
        status="partial", evidence_kind="student_statement",
        evidence_excerpt="x", interpretation="y", confidence="medium",
    )


async def test_named_slugs_scope_primary(conn) -> None:
    summarizer = _make_summarizer(conn)
    course_repo = CourseRepository(conn)
    run = await _seed_run_with_two_objectives(course_repo)
    await _give_student_evidence_in_run(EvidenceRepository(conn), run.id)

    primary, secondary = await summarizer._objectives_for_mentor_standalone("42", ["loops"])

    assert set(primary.keys()) == {"loops"}
    assert secondary == {}


async def test_no_slugs_loads_all_active(conn) -> None:
    summarizer = _make_summarizer(conn)
    course_repo = CourseRepository(conn)
    run = await _seed_run_with_two_objectives(course_repo)
    await _give_student_evidence_in_run(EvidenceRepository(conn), run.id)

    primary, secondary = await summarizer._objectives_for_mentor_standalone("42", [])

    assert set(primary.keys()) == {"loops", "recursion"}
    assert secondary == {}


async def test_unknown_named_slug_is_dropped(conn) -> None:
    summarizer = _make_summarizer(conn)
    course_repo = CourseRepository(conn)
    run = await _seed_run_with_two_objectives(course_repo)
    await _give_student_evidence_in_run(EvidenceRepository(conn), run.id)

    primary, _ = await summarizer._objectives_for_mentor_standalone(
        "42", ["loops", "does-not-exist"]
    )

    assert set(primary.keys()) == {"loops"}


async def test_unapproved_objectives_excluded(conn) -> None:
    summarizer = _make_summarizer(conn)
    course_repo = CourseRepository(conn)
    run = await _seed_run_with_two_objectives(course_repo)
    await course_repo.create_objective(
        objective_uid="o3", course_run_id=run.id, module_id=None,
        slug="draft-obj", label="Draft", status="candidate",
    )
    await _give_student_evidence_in_run(EvidenceRepository(conn), run.id)

    primary, _ = await summarizer._objectives_for_mentor_standalone("42", [])

    assert "draft-obj" not in primary


async def test_no_evidence_yields_no_objectives(conn) -> None:
    """A brand-new student with no evidence resolves no run; load nothing gracefully."""
    summarizer = _make_summarizer(conn)
    course_repo = CourseRepository(conn)
    await _seed_run_with_two_objectives(course_repo)

    primary, secondary = await summarizer._objectives_for_mentor_standalone("99", [])

    assert primary == {} and secondary == {}
