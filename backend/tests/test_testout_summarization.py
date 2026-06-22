"""Test-out (assessor) summarization: a standalone session with a target objective
produces objective-anchored evidence tagged ``test_out``, and the strict gate
downgrades a low-confidence ``mastered`` to ``partial``."""

from __future__ import annotations

from pathlib import Path

import aiosqlite
import pytest

from mira.storage.base import Message
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SCHEMA_PATH
from mira.summarization.summarizer import Summarizer

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"

_MESSAGES = [
    Message(role="user", content="A context manager opens a file and closes it for you.", ts="t1"),
    Message(role="assistant", content="Show me how you'd read a file line by line.", ts="t2"),
    Message(role="user", content="with open(p) as f: for line in f: ... — it auto-closes.", ts="t3"),
]


class MockLLM:
    def __init__(self, response: str) -> None:
        self._response = response
        self.systems: list[str] = []

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        self.systems.append(system)
        return self._response


def _evidence(status: str, confidence: str) -> str:
    return (
        '{"exercise_outcome":{"status":"not_applicable","rationale":"test-out"},'
        '"objective_evidence":[{"objective_slug":"files-io","status":"' + status + '",'
        '"evidence_kind":"student_statement","evidence_excerpt":"with open(p) as f: ...",'
        '"interpretation":"Explained context-managed file IO unaided.",'
        '"confidence":"' + confidence + '"}],'
        '"freeform_observations":[],"anchors":[],"open_threads":[]}'
    )


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "test.sqlite") as db:
        await db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        yield db


async def _seed(conn) -> tuple[CourseRepository, int, int]:
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run-t", template_id=None, slug="t-run", title="T Run"
    )
    objective = await course_repo.create_objective(
        objective_uid="obj-files", course_run_id=run.id, module_id=None,
        slug="files-io", label="File IO", description="Read and write files",
        success_criteria="Open, read, and close files safely.",
    )
    await conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at, testout_objective_id)"
        " VALUES ('testout-1', 'testout', 1, '2026-01-01T00:00:00', ?)",
        (objective.id,),
    )
    await conn.commit()
    return course_repo, run.id, objective.id


def _summarizer(conn, response: str) -> Summarizer:
    return Summarizer(
        llm=MockLLM(response),
        profile_repo=ProfileRepository(conn),
        prompts_dir=PROMPTS_DIR,
        evidence_repo=EvidenceRepository(conn),
        exercise_repo=ExerciseRepository(conn),
        course_repo=CourseRepository(conn),
        audit_repo=PipelineAuditRepository(conn),
        model="test-model",
    )


async def test_testout_evidence_is_objective_anchored_and_tagged(conn) -> None:
    _, run_id, objective_id = await _seed(conn)
    summarizer = _summarizer(conn, _evidence("mastered", "high"))

    await summarizer.run_pipeline("testout-1", 1, "testout", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="testout-1")
    assert len(events) == 1
    ev = events[0]
    assert ev.objective_id == objective_id
    assert ev.course_run_id == run_id
    assert ev.status == "mastered"
    assert ev.source_json["assessment_mode"] == "test_out"


async def test_low_confidence_mastered_is_downgraded_to_partial(conn) -> None:
    await _seed(conn)
    summarizer = _summarizer(conn, _evidence("mastered", "medium"))

    await summarizer.run_pipeline("testout-1", 1, "testout", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="testout-1")
    assert events[0].status == "partial"
    assert events[0].source_json["assessment_mode"] == "test_out"
