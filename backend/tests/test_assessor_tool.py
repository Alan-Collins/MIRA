"""``submit_for_assessment`` runs the independent extraction pipeline AND refreshes
the student's derived objective state, so the evidence it writes (including a
``partial`` on a non-pass — the criteria they did demonstrate) surfaces in My Skills
and the mentor view rather than sitting invisible in the event log."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mira.learning.state_service import LearningStateService
from mira.orchestration.tools.assessor import AssessorToolExecutor
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository
from mira.summarization.summarizer import Summarizer

from .conftest import seed_users

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


class MockLLM:
    def __init__(self, response: str) -> None:
        self._response = response

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        return self._response


def _evidence(status: str, confidence: str) -> str:
    return (
        '{"exercise_outcome":{"status":"not_applicable","rationale":"test-out"},'
        '"objective_evidence":[{"objective_slug":"files-io","status":"' + status + '",'
        '"evidence_kind":"student_statement","evidence_excerpt":"with open(p) as f: ...",'
        '"interpretation":"Demonstrated some criteria but not all.",'
        '"confidence":"' + confidence + '"}],'
        '"freeform_observations":[],"anchors":[],"open_threads":[]}'
    )


@pytest.fixture
async def repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "student-1"))
    try:
        yield repo
    finally:
        await repo.close()


async def _seed_testout(repo: SqliteRepository):
    conn = repo._conn
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run-t", template_id=None, slug="t-run", title="T Run"
    )
    objective = await course_repo.create_objective(
        objective_uid="obj-files", course_run_id=run.id, module_id=None,
        slug="files-io", label="File IO", description="Read and write files",
        success_criteria="Open, read, and close files safely.",
    )
    await repo.ensure_session("testout-1", kind="testout", user_id="1")
    await repo.set_session_testout_objective("testout-1", objective.id)
    await repo.append_message("testout-1", "user", "A context manager closes files.")
    await repo.append_message("testout-1", "assistant", "Show me reading a file.")
    await repo.append_message("testout-1", "user", "with open(p) as f: ...")
    return course_repo, run, objective


def _executor(repo, course_repo, objective, response, events: list) -> AssessorToolExecutor:
    conn = repo._conn
    evidence_repo = EvidenceRepository(conn)
    summarizer = Summarizer(
        llm=MockLLM(response) if isinstance(response, str) else response,
        profile_repo=ProfileRepository(conn),
        prompts_dir=PROMPTS_DIR,
        evidence_repo=evidence_repo,
        exercise_repo=ExerciseRepository(conn),
        course_repo=course_repo,
        audit_repo=PipelineAuditRepository(conn),
        model="test-model",
    )
    state_service = LearningStateService(
        evidence_repo=evidence_repo, course_repo=course_repo
    )

    async def _broadcast(conv_id: str, msg) -> None:
        events.append((conv_id, msg.type, msg.state))

    return AssessorToolExecutor(
        conv_id="testout-1",
        user_id=1,
        objective=objective,
        summarizer=summarizer,
        conv_repo=repo,
        evidence_repo=evidence_repo,
        state_service=state_service,
        broadcast=_broadcast,
    )


async def test_non_pass_records_partial_state(repo: SqliteRepository) -> None:
    course_repo, run, objective = await _seed_testout(repo)
    broadcasts: list = []
    executor = _executor(repo, course_repo, objective, _evidence("partial", "high"), broadcasts)

    result = json.loads(await executor.execute("submit_for_assessment", {}))

    assert result["verdict"] == "not_passed"
    state = await EvidenceRepository(repo._conn).get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id
    )
    assert state is not None
    assert state.current_status == "partial"
    # Brackets the grading with an assessing indicator.
    assert [(t, s) for _, t, s in broadcasts] == [
        ("assessment_status", "running"),
        ("assessment_status", "done"),
    ]


async def test_pass_records_mastered_state(repo: SqliteRepository) -> None:
    course_repo, run, objective = await _seed_testout(repo)
    broadcasts: list = []
    executor = _executor(repo, course_repo, objective, _evidence("mastered", "high"), broadcasts)

    result = json.loads(await executor.execute("submit_for_assessment", {}))

    assert result["verdict"] == "passed"
    state = await EvidenceRepository(repo._conn).get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id
    )
    assert state is not None
    assert state.current_status == "mastered"


def _per_criterion_evidence(items: list[tuple[str, str, str]]) -> str:
    """items: (criterion_uid, status, confidence) per criterion."""
    entries = ",".join(
        '{"objective_slug":"files-io","criterion_uid":"' + uid + '","status":"' + status + '",'
        '"evidence_kind":"student_statement","evidence_excerpt":"…",'
        '"interpretation":"Per-criterion verdict.","confidence":"' + conf + '"}'
        for uid, status, conf in items
    )
    return (
        '{"exercise_outcome":{"status":"not_applicable","rationale":"test-out"},'
        '"objective_evidence":[' + entries + '],'
        '"freeform_observations":[],"anchors":[],"open_threads":[]}'
    )


async def test_pass_flips_objective_when_remaining_criteria_mastered(
    repo: SqliteRepository,
) -> None:
    course_repo, run, objective = await _seed_testout(repo)
    conn = repo._conn
    evidence_repo = EvidenceRepository(conn)
    crit_a = await course_repo.create_criterion(objective.id, position=0, label="Open files")
    crit_b = await course_repo.create_criterion(objective.id, position=1, label="Close files")
    # A was mastered in a prior session: a real event in the log (the roll-up
    # re-derives from events, so prior mastery must be seeded as an event).
    await evidence_repo.append_event(
        event_uid="ev-prior-a", user_id="1", course_run_id=run.id,
        objective_id=objective.id, criterion_id=crit_a.id, exercise_id=None,
        conv_id="exercise-earlier", session_id=None, status="mastered",
        evidence_kind="student_statement", evidence_excerpt="…",
        interpretation="Mastered opening files earlier.", confidence="high",
        source_json={},
    )
    broadcasts: list = []
    executor = _executor(
        repo, course_repo, objective,
        _per_criterion_evidence([(crit_b.criterion_uid, "mastered", "high")]),
        broadcasts,
    )

    result = json.loads(await executor.execute("submit_for_assessment", {}))

    assert result["verdict"] == "passed"
    state = await EvidenceRepository(conn).get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id
    )
    assert state is not None and state.current_status == "mastered"


async def test_partial_sweep_does_not_pass(repo: SqliteRepository) -> None:
    course_repo, run, objective = await _seed_testout(repo)
    conn = repo._conn
    crit_a = await course_repo.create_criterion(objective.id, position=0, label="Open files")
    crit_b = await course_repo.create_criterion(objective.id, position=1, label="Close files")
    # Both criteria unmastered; the student masters only A this session.
    broadcasts: list = []
    executor = _executor(
        repo, course_repo, objective,
        _per_criterion_evidence(
            [(crit_a.criterion_uid, "mastered", "high"),
             (crit_b.criterion_uid, "struggling", "high")]
        ),
        broadcasts,
    )

    result = json.loads(await executor.execute("submit_for_assessment", {}))

    # One mastered criterion among unmastered ones must NOT pass the objective.
    assert result["verdict"] == "not_passed"
    state = await EvidenceRepository(conn).get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id
    )
    assert state is not None and state.current_status != "mastered"


async def test_assessment_status_done_emitted_on_failure(repo: SqliteRepository) -> None:
    course_repo, _run, objective = await _seed_testout(repo)
    broadcasts: list = []

    class BoomLLM:
        async def complete(self, *, system: str, messages: list, **kwargs) -> str:
            raise RuntimeError("boom")

    executor = _executor(repo, course_repo, objective, BoomLLM(), broadcasts)

    result = json.loads(await executor.execute("submit_for_assessment", {}))

    assert result["error"] == "assessment_failed"
    # The indicator still clears even when grading errors out.
    assert [(t, s) for _, t, s in broadcasts] == [
        ("assessment_status", "running"),
        ("assessment_status", "done"),
    ]
