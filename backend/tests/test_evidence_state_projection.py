"""The extraction pipeline projects its evidence into the derived state cache.

``learning_evidence_events`` is an append-only log, but every mastery surface —
manager reporting, "My Skills", the mentor brief — reads the rolled-up
``student_objective_states`` / ``student_criterion_states`` instead. Extraction is
the only moment new evidence comes into being, so it is the only place that can
keep the two in step. Without this projection a student can master a criterion in
a session and have no view anywhere report it.
"""

from __future__ import annotations

from pathlib import Path

import aiosqlite
import pytest

from .conftest import seed_users
from mira.learning.state_service import LearningStateService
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
    Message(role="user", content="Why does sed only replace the first tab?", ts="t1"),
    Message(role="assistant", content="Good question — what do you think?", ts="t2"),
]


def _response(*, status: str, criterion_uid: str) -> str:
    return (
        '{"exercise_outcome":{"status":"completed","rationale":"Worked through it."},'
        '"objective_evidence":[{"objective_slug":"sed-operations","status":"' + status + '",'
        '"criterion_uid":"' + criterion_uid + '",'
        '"evidence_kind":"student_statement","evidence_excerpt":"Without the g flag it stops after the first match.",'
        '"interpretation":"The learner explains the behavioural difference.",'
        '"confidence":"high"}],"freeform_observations":[],"anchors":[],"open_threads":[]}'
    )


class MockLLM:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self._index = 0

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        response = self._responses[self._index]
        self._index += 1
        return response

    async def current_model(self) -> str:
        return "test-model"


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "test.sqlite") as db:
        await db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        await db.execute("PRAGMA foreign_keys = ON")
        await seed_users(db, (1, "anagha"))
        await db.execute(
            "INSERT INTO sessions (conv_id, kind, user_id, created_at)"
            " VALUES ('conv-1', 'broken_code', 1, '2024-01-01T00:00:00')"
        )
        await db.commit()
        yield db


@pytest.fixture
def state_service(conn) -> LearningStateService:
    return LearningStateService(
        evidence_repo=EvidenceRepository(conn), course_repo=CourseRepository(conn)
    )


@pytest.fixture
def make_summarizer(conn, state_service):
    def _factory(responses: list[str], *, state: bool = True) -> Summarizer:
        return Summarizer(
            llm=MockLLM(responses),
            profile_repo=ProfileRepository(conn),
            prompts_dir=PROMPTS_DIR,
            evidence_repo=EvidenceRepository(conn),
            exercise_repo=ExerciseRepository(conn),
            course_repo=CourseRepository(conn),
            audit_repo=PipelineAuditRepository(conn),
            state_service=state_service if state else None,
            model="test-model",
        )

    return _factory


async def _seed_exercise(conn):
    """One approved objective with two criteria, targeted by one exercise."""
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_1", template_id=None, slug="bash-2026", title="Bash 2026"
    )
    module = await course_repo.create_module(
        module_uid="mod_1", course_run_id=run.id, slug="text", title="Text tools"
    )
    objective = await course_repo.create_objective(
        objective_uid="obj_1",
        course_run_id=run.id,
        module_id=module.id,
        slug="sed-operations",
        label="Use sed to transform text",
        status="approved",
    )
    crit_a = await course_repo.create_criterion(
        objective.id, position=0, label="Explains the g flag"
    )
    crit_b = await course_repo.create_criterion(
        objective.id, position=1, label="Writes a substitution"
    )
    exercise = await ExerciseRepository(conn).create(
        kind="broken_code",
        title="tab to comma",
        course_run_id=run.id,
        module_id=module.id,
        objective_ids_json='["sed-operations"]',
    )
    await conn.execute(
        "UPDATE sessions SET exercise_id = ? WHERE conv_id = 'conv-1'", (exercise.id,)
    )
    await conn.commit()
    return run, objective, crit_a, crit_b


async def test_run_pipeline_projects_criterion_state(make_summarizer, conn) -> None:
    run, objective, crit_a, _crit_b = await _seed_exercise(conn)
    summarizer = make_summarizer(
        [_response(status="mastered", criterion_uid=crit_a.criterion_uid)]
    )

    await summarizer.run_pipeline("conv-1", "1", "broken_code", _MESSAGES)

    state = await EvidenceRepository(conn).get_criterion_state(
        user_id="1", course_run_id=run.id, criterion_id=crit_a.id
    )
    assert state is not None
    assert state.current_status == "mastered"


async def test_run_pipeline_projects_objective_rollup(make_summarizer, conn) -> None:
    run, objective, crit_a, _crit_b = await _seed_exercise(conn)
    summarizer = make_summarizer(
        [_response(status="mastered", criterion_uid=crit_a.criterion_uid)]
    )

    await summarizer.run_pipeline("conv-1", "1", "broken_code", _MESSAGES)

    state = await EvidenceRepository(conn).get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id
    )
    assert state is not None
    # One of two criteria mastered rolls the objective up to `partial`.
    assert state.current_status == "partial"


async def test_second_pass_refreshes_an_existing_state(make_summarizer, conn) -> None:
    """The projection is not a one-shot fill: later evidence must move the cache.

    The mentor brief's lazy backfill only ever ran when a student had *no* state
    rows, so the second session's evidence never reached any view.
    """
    run, objective, crit_a, crit_b = await _seed_exercise(conn)
    first = make_summarizer(
        [_response(status="mastered", criterion_uid=crit_a.criterion_uid)]
    )
    await first.run_pipeline("conv-1", "1", "broken_code", _MESSAGES)

    second = make_summarizer(
        [_response(status="mastered", criterion_uid=crit_b.criterion_uid)]
    )
    await second.run_pipeline("conv-1", "1", "broken_code", _MESSAGES)

    repo = EvidenceRepository(conn)
    second_state = await repo.get_criterion_state(
        user_id="1", course_run_id=run.id, criterion_id=crit_b.id
    )
    assert second_state is not None
    assert second_state.current_status == "mastered"
    objective_state = await repo.get_objective_state(
        user_id="1", course_run_id=run.id, objective_id=objective.id
    )
    assert objective_state is not None
    # Both criteria mastered now, so the objective rolls all the way up.
    assert objective_state.current_status == "mastered"


async def test_batch_path_projects_state(make_summarizer, conn) -> None:
    """The deferred path must project too — a batched summary is the same summary."""
    run, _objective, crit_a, _crit_b = await _seed_exercise(conn)
    summarizer = make_summarizer([])
    call = await summarizer.prepare_evidence_call(
        conv_id="conv-1",
        user_id="1",
        messages=_MESSAGES,
        persona_name="broken_code",
        session_id="1_broken_code_1",
    )
    payload = {
        "call": call.to_payload(),
        "messages": [
            {"role": m.role, "content": m.content, "ts": m.ts, "id": 0} for m in _MESSAGES
        ],
    }

    await summarizer.apply_batch_result(
        payload, _response(status="mastered", criterion_uid=crit_a.criterion_uid)
    )

    state = await EvidenceRepository(conn).get_criterion_state(
        user_id="1", course_run_id=run.id, criterion_id=crit_a.id
    )
    assert state is not None
    assert state.current_status == "mastered"


async def test_pipeline_runs_without_a_state_service(make_summarizer, conn) -> None:
    """The dependency is optional — evidence extraction still works without it."""
    _run, _objective, crit_a, _crit_b = await _seed_exercise(conn)
    summarizer = make_summarizer(
        [_response(status="mastered", criterion_uid=crit_a.criterion_uid)], state=False
    )

    await summarizer.run_pipeline("conv-1", "1", "broken_code", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert [e.status for e in events] == ["mastered"]


async def test_projection_failure_does_not_lose_the_session_summary(
    make_summarizer, conn, state_service, monkeypatch
) -> None:
    """Best-effort: the events are already durable and the next pass recomputes.

    Failing the pipeline here would cost the session its summary over a cache the
    following session rebuilds from the whole log anyway.
    """
    _run, _objective, crit_a, _crit_b = await _seed_exercise(conn)

    async def _boom(**kwargs):
        raise RuntimeError("roll-up exploded")

    monkeypatch.setattr(state_service, "derive_for_student", _boom)
    summarizer = make_summarizer(
        [_response(status="mastered", criterion_uid=crit_a.criterion_uid)]
    )

    await summarizer.run_pipeline("conv-1", "1", "broken_code", _MESSAGES)

    assert await ProfileRepository(conn).count_persona_sessions("1", "broken_code") == 1
