"""Defect 3 — a misconception raised and abandoned in the same session.

The extractor detects both halves. It could only ever record the first, because
`resolved_misconceptions` references prior misconceptions by an `id` that does not
exist yet for one created this pass — so the model invents an id and the persister
drops the resolution. The misconception then stays open forever:
`_apply_misconception_override` forces the objective to `misconception` until an
explicit resolution arrives, and mastering every criterion cannot clear it.

In the UAT corpus a student mispredicted a `while` loop, then one turn later —
answering a question rather than being told — said "when x becomes 0, while loop
evaluates to false". She sits in the worst state the system has, for a belief she
abandoned in the same breath.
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
    Message(role="user", content="I think it prints 3 2 1 0 -1 -2.", ts="t1"),
    Message(role="assistant", content="What happens when x is 0?", ts="t2"),
    Message(role="user", content="Oh — when x becomes 0 the while is false.", ts="t3"),
]


class MockLLM:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self._index = 0

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        response = self._responses[self._index]
        self._index += 1
        return response

    async def current_model(self) -> str:
        return "tier-model"


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "samepass.sqlite") as db:
        await db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        await db.execute(
            "INSERT INTO sessions (conv_id, kind, user_id, created_at)"
            " VALUES ('conv-1', 'predict_run', 'alice', '2024-01-01T00:00:00')"
        )
        await db.commit()
        yield db


def _summarizer(conn, responses: list[str]) -> Summarizer:
    return Summarizer(
        llm=MockLLM(responses),
        profile_repo=ProfileRepository(conn),
        prompts_dir=PROMPTS_DIR,
        evidence_repo=EvidenceRepository(conn),
        exercise_repo=ExerciseRepository(conn),
        course_repo=CourseRepository(conn),
        audit_repo=PipelineAuditRepository(conn),
        model="test-model",
    )


async def _seed(conn) -> int:
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_1", template_id=None, slug="intro-python", title="Intro Python"
    )
    module = await course_repo.create_module(
        module_uid="mod_1", course_run_id=run.id, slug="loops", title="Loops"
    )
    objective = await course_repo.create_objective(
        objective_uid="obj_1", course_run_id=run.id, module_id=module.id,
        slug="while-loops-and-boolean-conditions", label="While loops",
    )
    await course_repo.create_criterion(
        objective.id, position=0, label="Student explains loop termination."
    )
    exercise = await ExerciseRepository(conn).create(
        kind="predict_run", title="Trace the loop",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json=json.dumps(["while-loops-and-boolean-conditions"]),
    )
    await conn.execute(
        "UPDATE sessions SET exercise_id = ? WHERE conv_id = 'conv-1'", (exercise.id,)
    )
    await conn.commit()
    return objective.id


def _response(*, resolved: bool) -> str:
    misconception = {
        "objective_slug": "while-loops-and-boolean-conditions",
        "criterion_uid": None,
        "evidence_kind": "student_statement",
        "evidence_excerpt": "I think it prints 3 2 1 0 -1 -2.",
        "interpretation": "Believes a while loop continues past zero into negatives.",
        "confidence": "high",
        "resolved_in_session": resolved,
    }
    if resolved:
        misconception["resolution_excerpt"] = (
            "when x becomes 0 the while is false"
        )
        misconception["resolution_interpretation"] = (
            "Correctly explained that the loop terminates when x reaches zero."
        )
    return json.dumps({
        "exercise_outcome": {"status": "completed", "rationale": "worked through it"},
        "objective_evidence": [],
        "misconceptions": [misconception],
        "freeform_observations": [], "anchors": [], "open_threads": [],
    })


async def test_a_same_pass_resolution_writes_both_events(conn) -> None:
    await _seed(conn)
    summarizer = _summarizer(conn, [_response(resolved=True)])

    await summarizer.run_pipeline("conv-1", "alice", "predict_run", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    by_status = {e.status: e for e in events}
    assert "misconception" in by_status
    assert "misconception_resolved" in by_status
    assert (
        by_status["misconception_resolved"].resolves_event_uid
        == by_status["misconception"].event_uid
    ), "the resolution must point at the misconception written this pass"


async def test_a_same_pass_resolution_leaves_no_open_misconception(conn) -> None:
    """The point of the fix: the ledger entry does not stay open forever."""
    await _seed(conn)
    summarizer = _summarizer(conn, [_response(resolved=True)])

    await summarizer.run_pipeline("conv-1", "alice", "predict_run", _MESSAGES)

    still_open = await EvidenceRepository(conn).list_open_misconceptions(
        user_id="alice"
    )
    assert still_open == []


async def test_an_unresolved_misconception_is_unchanged(conn) -> None:
    """The regression guard: the ordinary case must still open a ledger entry."""
    await _seed(conn)
    summarizer = _summarizer(conn, [_response(resolved=False)])

    await summarizer.run_pipeline("conv-1", "alice", "predict_run", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert [e.status for e in events] == ["misconception"]
    still_open = await EvidenceRepository(conn).list_open_misconceptions(
        user_id="alice"
    )
    assert len(still_open) == 1


async def test_the_resolution_carries_the_misconceptions_scope(conn) -> None:
    """The paired event must inherit the objective/run it resolves, or it cannot
    clear the override it exists to clear."""
    objective_id = await _seed(conn)
    summarizer = _summarizer(conn, [_response(resolved=True)])

    await summarizer.run_pipeline("conv-1", "alice", "predict_run", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    resolution = next(e for e in events if e.status == "misconception_resolved")
    assert resolution.objective_id == objective_id
    assert resolution.course_run_id is not None
    assert resolution.evidence_excerpt == "when x becomes 0 the while is false"


async def test_a_second_pass_does_not_duplicate_the_resolution(conn) -> None:
    """Incremental summarisation re-runs constantly. The misconception dedupe
    already short-circuits before the append, and the paired resolution has to
    inherit that guard — a duplicated resolution would be invisible."""
    await _seed(conn)
    summarizer = _summarizer(conn, [_response(resolved=True), _response(resolved=True)])

    await summarizer.run_pipeline("conv-1", "alice", "predict_run", _MESSAGES)
    await summarizer.run_pipeline("conv-1", "alice", "predict_run", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    statuses = sorted(e.status for e in events)
    assert statuses == ["misconception", "misconception_resolved"]
