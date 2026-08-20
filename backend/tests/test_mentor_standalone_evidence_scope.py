"""Defect 1 — a flagged mentor-standalone session's evidence must resolve.

Two code paths do the same objective scoping: the one that builds the extractor's
context, and the one that writes its output back. Only the first knew about mentor
sessions, so the extractor scored the right rubric and the writer could not resolve
it — every event landed with objective_id, criterion_id and course_run_id all NULL.
"""

from __future__ import annotations

import json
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

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"

_MESSAGES = [
    Message(role="user", content="Why did that redirect overwrite my file?", ts="t1"),
    Message(role="assistant", content="Because `>` truncates.", ts="t2"),
]


class MockLLM:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self._index = 0
        self.calls: list[dict] = []

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        self.calls.append({"system": system, "messages": messages, "kwargs": kwargs})
        response = self._responses[self._index]
        self._index += 1
        return response

    async def current_model(self) -> str:
        return "tier-model"


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "mentor_scope.sqlite") as db:
        await db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        await db.commit()
        yield db


def _summarizer(conn, responses: list[str]) -> tuple[Summarizer, MockLLM]:
    llm = MockLLM(responses)
    return (
        Summarizer(
            llm=llm,
            profile_repo=ProfileRepository(conn),
            prompts_dir=PROMPTS_DIR,
            evidence_repo=EvidenceRepository(conn),
            exercise_repo=ExerciseRepository(conn),
            course_repo=CourseRepository(conn),
            audit_repo=PipelineAuditRepository(conn),
            model="test-model",
        ),
        llm,
    )


async def _seed_rubric(conn) -> tuple[int, str]:
    """A started module with one approved objective carrying one criterion."""
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_1", template_id=None, slug="biol7200", title="BIOL 7200"
    )
    module = await course_repo.create_module(
        module_uid="mod_1",
        course_run_id=run.id,
        slug="bash-1",
        title="Bash 1",
        starts_at="2020-01-01T00:00:00+00:00",
    )
    objective = await course_repo.create_objective(
        objective_uid="obj_1",
        course_run_id=run.id,
        module_id=module.id,
        slug="output-redirection",
        label="Redirect command output",
        status="approved",
    )
    criterion = await course_repo.create_criterion(
        objective.id,
        position=0,
        label="Student writes a command redirecting stdout to a file.",
        verb="writes_implements",
    )
    return run.id, criterion.criterion_uid


async def _seed_flagged_mentor_session(conn, *, slugs: list[str]) -> None:
    await conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at,"
        " learning_signal_objective_slugs)"
        " VALUES ('mentor-standalone-1', 'mentor_standalone', 'alice',"
        " '2024-01-01T00:00:00', ?)",
        (json.dumps(slugs),),
    )
    await conn.commit()


async def _seed_prior_evidence(conn, run_id: int) -> None:
    """`_resolve_student_course_run_id` infers the run from the student's history."""
    await EvidenceRepository(conn).append_event(
        event_uid="ev_prior",
        user_id="alice",
        course_run_id=run_id,
        objective_id=None,
        exercise_id=None,
        conv_id="some-earlier-conv",
        session_id="alice_pair_coder_1",
        status="partial",
        evidence_kind="student_statement",
        evidence_excerpt="earlier work",
        interpretation="earlier work",
        confidence="medium",
    )


def _response(criterion_uid: str | None) -> str:
    return json.dumps({
        "exercise_outcome": {"status": "insufficient_evidence", "rationale": "chat"},
        "objective_evidence": [{
            "objective_slug": "output-redirection",
            "criterion_uid": criterion_uid,
            "status": "partial",
            "evidence_kind": "student_statement",
            "evidence_excerpt": "So `>` wipes the file before writing.",
            "interpretation": "Stated the truncation behaviour after the mentor explained it.",
            "confidence": "medium",
            "guided": True,
        }],
        "freeform_observations": [], "anchors": [], "open_threads": [],
    })


async def test_mentor_standalone_evidence_resolves_objective_and_run(conn) -> None:
    """The scored objective, its criterion, and the course run all land on the row."""
    run_id, criterion_uid = await _seed_rubric(conn)
    await _seed_flagged_mentor_session(conn, slugs=["output-redirection"])
    await _seed_prior_evidence(conn, run_id)
    summarizer, _ = _summarizer(conn, [_response(criterion_uid)])

    await summarizer.run_pipeline(
        "mentor-standalone-1", "alice", "mentor_standalone", _MESSAGES
    )

    events = [
        e for e in await EvidenceRepository(conn).list_events(
            conv_id="mentor-standalone-1"
        )
    ]
    assert len(events) == 1
    event = events[0]
    assert event.objective_id is not None, "objective_slug must resolve"
    assert event.criterion_id is not None, "criterion_uid must resolve"
    assert event.course_run_id == run_id, "the run must be inferred from the student"


async def test_mentor_standalone_evidence_still_tagged_assisted(conn) -> None:
    """Resolving the scope must not disturb the guided/assistance cap."""
    run_id, criterion_uid = await _seed_rubric(conn)
    await _seed_flagged_mentor_session(conn, slugs=["output-redirection"])
    await _seed_prior_evidence(conn, run_id)
    summarizer, _ = _summarizer(conn, [_response(criterion_uid)])

    await summarizer.run_pipeline(
        "mentor-standalone-1", "alice", "mentor_standalone", _MESSAGES
    )

    events = await EvidenceRepository(conn).list_events(conv_id="mentor-standalone-1")
    assert events[0].source_json["assistance_context"] == "mentor_standalone"


async def test_mentor_standalone_unflagged_slugs_scope_to_whole_rubric(conn) -> None:
    """A mentor that named no objectives assesses against the active rubric."""
    run_id, criterion_uid = await _seed_rubric(conn)
    await _seed_flagged_mentor_session(conn, slugs=[])
    await _seed_prior_evidence(conn, run_id)
    summarizer, _ = _summarizer(conn, [_response(criterion_uid)])

    await summarizer.run_pipeline(
        "mentor-standalone-1", "alice", "mentor_standalone", _MESSAGES
    )

    events = await EvidenceRepository(conn).list_events(conv_id="mentor-standalone-1")
    assert events[0].objective_id is not None
    assert events[0].course_run_id == run_id


async def test_mentor_standalone_without_prior_evidence_scopes_nothing(conn) -> None:
    """A student whose first-ever session is a mentor chat has no run to infer.

    Documented boundary, not an aspiration: `_resolve_student_course_run_id` reads
    the student's own evidence history, so there is nothing to read yet and no
    rubric goes into scope. The pass still completes and writes a summary; it just
    has no objectives to score against.
    """
    await _seed_rubric(conn)
    await _seed_flagged_mentor_session(conn, slugs=["output-redirection"])
    summarizer, _llm = _summarizer(conn, [json.dumps({
        "exercise_outcome": {"status": "insufficient_evidence", "rationale": "chat"},
        "objective_evidence": [],
        "freeform_observations": [], "anchors": [], "open_threads": [],
    })])

    await summarizer.run_pipeline(
        "mentor-standalone-1", "alice", "mentor_standalone", _MESSAGES
    )

    logs = await PipelineAuditRepository(conn).list_logs(
        pipeline_name="learning_evidence_extraction"
    )
    assert logs[0].input_json["objectives"] == [], (
        "no evidence history means no rubric in scope"
    )
    events = await EvidenceRepository(conn).list_events(conv_id="mentor-standalone-1")
    assert events == []
