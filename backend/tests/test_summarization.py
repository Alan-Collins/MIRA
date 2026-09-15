"""Tests for ProfileRepository and Summarizer pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import aiosqlite
import pytest

from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SCHEMA_PATH
from mira.storage.base import Message
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.summarization.summarizer import Summarizer

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "test.sqlite") as db:
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        await db.executescript(schema)
        # sessions row needed for the FK in session_summaries
        await db.execute(
            "INSERT INTO sessions (conv_id, kind, created_at) VALUES ('conv-1', 'ta', '2024-01-01T00:00:00')"
        )
        await db.commit()
        yield db


@pytest.fixture
def repo(conn):
    return ProfileRepository(conn)


class MockLLM:
    """Returns responses in sequence; records system prompts for assertion."""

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
        # Stands in for the deployment-wide tier → concrete model resolution.
        return "tier-model"


# ---------------------------------------------------------------------------
# ProfileRepository
# ---------------------------------------------------------------------------


async def test_save_session_summary_persists(repo: ProfileRepository) -> None:
    await repo.save_session_summary(
        conv_id="conv-1",
        user_id="alice",
        persona_name="TA",
        session_id="alice_TA_1",
        summary_text="[MASTERED] recursion",
    )
    count = await repo.count_persona_sessions("alice", "TA")
    assert count == 1


async def test_count_persona_sessions_zero_initially(repo: ProfileRepository) -> None:
    assert await repo.count_persona_sessions("alice", "TA") == 0


async def test_count_persona_sessions_increments(repo: ProfileRepository) -> None:
    for i in range(3):
        await repo.save_session_summary(
            conv_id="conv-1",
            user_id="alice",
            persona_name="TA",
            session_id=f"alice_TA_{i + 1}",
            summary_text=f"summary {i}",
        )
    assert await repo.count_persona_sessions("alice", "TA") == 3


# ---------------------------------------------------------------------------
# Summarizer — pipeline orchestration
# ---------------------------------------------------------------------------


@pytest.fixture
def make_summarizer(repo: ProfileRepository, conn):
    def _factory(responses: list[str], *, full: bool = False) -> tuple[Summarizer, MockLLM]:
        llm = MockLLM(responses)
        kwargs = {}
        if full:
            kwargs = {
                "evidence_repo": EvidenceRepository(conn),
                "exercise_repo": ExerciseRepository(conn),
                "course_repo": CourseRepository(conn),
                "audit_repo": PipelineAuditRepository(conn),
                "model": "test-model",
            }
        s = Summarizer(llm=llm, profile_repo=repo, prompts_dir=PROMPTS_DIR, **kwargs)
        return s, llm
    return _factory


_MESSAGES = [
    Message(role="user", content="What is recursion?", ts="t1"),
    Message(role="assistant", content="A function calling itself.", ts="t2"),
]

# Real ISO timestamps, so a spliced popup can be ordered against them.
_SPLICE_MESSAGES = [
    Message(role="user", content="What is recursion?", ts="2024-01-01T00:00:00"),
    Message(role="assistant", content="A function calling itself.", ts="2024-01-01T00:01:00"),
]

_EVIDENCE_RESPONSE = (
    '{"exercise_outcome":{"status":"completed","rationale":"Hidden tests passed and the task was finished."},'
    '"objective_evidence":[{"objective_slug":"recursion-base-case","status":"partial",'
    '"evidence_kind":"student_statement","evidence_excerpt":"I think I can trace it now.",'
    '"interpretation":"Student showed some uptake but did not fully explain the base case.",'
    '"confidence":"medium"}],"freeform_observations":[],"anchors":[],"open_threads":[]}'
)

_NO_EVIDENCE_RESPONSE = (
    '{"exercise_outcome":{"status":"insufficient_evidence","rationale":"No objective evidence."},'
    '"objective_evidence":[],"freeform_observations":[],"anchors":[],"open_threads":[]}'
)


async def _seed_evidence_exercise(conn) -> int:
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_1",
        template_id=None,
        slug="intro-python",
        title="Intro Python",
    )
    module = await course_repo.create_module(
        module_uid="mod_1",
        course_run_id=run.id,
        slug="recursion",
        title="Recursion",
    )
    await course_repo.create_material(
        material_uid="mat_1",
        course_run_id=run.id,
        module_id=module.id,
        slug="recursion-notes",
        title="Recursion Notes",
        content_type="markdown",
        body="Base cases stop recursive calls.",
    )
    await course_repo.create_objective(
        objective_uid="obj_1",
        course_run_id=run.id,
        module_id=module.id,
        slug="recursion-base-case",
        label="Reason about recursion base cases",
    )
    exercise = await ExerciseRepository(conn).create(
        kind="pair_coding",
        title="Trace recursion",
        course_run_id=run.id,
        module_id=module.id,
        objective_ids_json='["recursion-base-case"]',
        completion_criteria="Implement the function and explain the base case.",
        hidden_tests="assert f(0) == 0",
        starter_code="def f(n):\n    return n\n",
        starter_code_language="python",
    )
    await conn.execute(
        "UPDATE sessions SET exercise_id = ?, code_snapshot_language = 'python',"
        " code_snapshot_content = 'def f(n):\\n    return n\\n' WHERE conv_id = 'conv-1'",
        (exercise.id,),
    )
    await conn.commit()
    return exercise.id


async def _seed_ta_evidence_exercise(conn) -> int:
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_ta",
        template_id=None,
        slug="intro-python-ta",
        title="Intro Python TA",
    )
    module = await course_repo.create_module(
        module_uid="mod_ta",
        course_run_id=run.id,
        slug="recursion-ta",
        title="Recursion TA",
    )
    await course_repo.create_objective(
        objective_uid="obj_ta",
        course_run_id=run.id,
        module_id=module.id,
        slug="recursion-base-case",
        label="Reason about recursion base cases",
    )
    ta_topics = [
        {
            "uid": "base-case",
            "question": "Why does recursion need a base case?",
            "objective_references": [
                {"objective_slug": "recursion-base-case", "criterion_uids": []}
            ],
            "expected_answers": [
                "A base case stops recursive calls.",
                "Without a base case recursion may not terminate.",
            ],
        }
    ]
    exercise = await ExerciseRepository(conn).create(
        kind="ta_office_hours",
        title="Base Case Office Hours",
        topics=None,
        ta_topics_json=json.dumps(ta_topics),
        course_run_id=run.id,
        module_id=module.id,
        objective_ids_json='["recursion-base-case"]',
    )
    await conn.execute(
        "UPDATE sessions SET kind = 'student', exercise_id = ? WHERE conv_id = 'conv-1'",
        (exercise.id,),
    )
    await conn.commit()
    return exercise.id


async def _seed_popup_child_session(conn, *, conv_id: str, parent_conv_id: str | None) -> None:
    await conn.execute(
        "INSERT INTO sessions (conv_id, kind, parent_conv_id, user_id, exercise_id, created_at)"
        " VALUES (?, 'mentor', ?, 'alice', NULL, '2024-01-01T00:00:00')",
        (conv_id, parent_conv_id),
    )
    await conn.commit()


async def _objective_id_for_slug(conn, slug: str) -> int:
    async with conn.execute(
        "SELECT id FROM course_objectives WHERE slug = ?",
        (slug,),
    ) as cur:
        row = await cur.fetchone()
    assert row is not None
    return row[0]


async def _append_evidence_event(
    conn,
    *,
    conv_id: str,
    source_json: dict,
    evidence_excerpt: str = "The popup helped me see why the base case stops recursion.",
) -> None:
    await EvidenceRepository(conn).append_event(
        event_uid=f"ev_test_{uuid4().hex}",
        user_id="alice",
        course_run_id=None,
        objective_id=None,
        exercise_id=None,
        conv_id=conv_id,
        session_id="popup_session",
        status="partial",
        evidence_kind="student_statement",
        evidence_excerpt=evidence_excerpt,
        interpretation="Popup session evidence captured assisted uptake.",
        confidence="medium",
        source_json=source_json,
    )


async def test_run_pipeline_writes_structured_evidence_and_debug_summary(
    make_summarizer, repo: ProfileRepository, conn
) -> None:
    await _seed_evidence_exercise(conn)
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert len(events) == 1
    assert events[0].status == "partial"
    assert events[0].evidence_kind == "student_statement"
    assert events[0].objective_id is not None
    assert events[0].source_json["objective_slug"] == "recursion-base-case"
    assert await repo.count_persona_sessions("alice", "pair_coder") == 1
    assert "output_config" in llm.calls[0]["kwargs"]
    # Compound label encodes the session kind so spend can be attributed back to
    # the originating exercise type in the manager spend breakdown.
    assert llm.calls[0]["kwargs"]["label"] == "learning_evidence_extraction:pair_coder"


async def _seed_exercise_with_criteria(conn):
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_crit", template_id=None, slug="crit-course", title="Crit Course"
    )
    module = await course_repo.create_module(
        module_uid="mod_crit", course_run_id=run.id, slug="rec", title="Recursion"
    )
    objective = await course_repo.create_objective(
        objective_uid="obj_crit",
        course_run_id=run.id,
        module_id=module.id,
        slug="recursion-base-case",
        label="Recursion base cases",
        status="approved",
    )
    crit_a = await course_repo.create_criterion(
        objective.id, position=0, label="Identifies the base case"
    )
    crit_b = await course_repo.create_criterion(
        objective.id, position=1, label="Explains termination"
    )
    exercise = await ExerciseRepository(conn).create(
        kind="pair_coding",
        title="Trace recursion",
        course_run_id=run.id,
        module_id=module.id,
        objective_ids_json='["recursion-base-case"]',
    )
    await conn.execute(
        "UPDATE sessions SET exercise_id = ? WHERE conv_id = 'conv-1'", (exercise.id,)
    )
    await conn.commit()
    return objective, crit_a, crit_b


async def test_run_pipeline_resolves_criterion_uid_on_evidence(
    make_summarizer, conn
) -> None:
    objective, crit_a, crit_b = await _seed_exercise_with_criteria(conn)
    response = json.dumps(
        {
            "exercise_outcome": {"status": "completed", "rationale": "done"},
            "objective_evidence": [
                {
                    "objective_slug": "recursion-base-case",
                    "criterion_uid": crit_a.criterion_uid,
                    "status": "mastered",
                    "evidence_kind": "student_statement",
                    "evidence_excerpt": "The base case stops recursion.",
                    "interpretation": "Named the base case.",
                    "confidence": "high",
                },
                {
                    "objective_slug": "recursion-base-case",
                    "criterion_uid": crit_b.criterion_uid,
                    "status": "partial",
                    "evidence_kind": "student_statement",
                    "evidence_excerpt": "It eventually ends.",
                    "interpretation": "Vague on termination.",
                    "confidence": "medium",
                },
            ],
            "freeform_observations": [],
            "anchors": [],
            "open_threads": [],
        }
    )
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    by_crit = {e.criterion_id: e.status for e in events}
    # Both criteria resolve.
    assert by_crit == {crit_a.id: "mastered", crit_b.id: "partial"}


def _evidence_response(outcome_status: str, items: list[dict]) -> str:
    return json.dumps(
        {
            "exercise_outcome": {"status": outcome_status, "rationale": "llm verdict"},
            "objective_evidence": [
                {
                    "objective_slug": "recursion-base-case",
                    "criterion_uid": item["uid"],
                    "status": item["status"],
                    "evidence_kind": "student_statement",
                    "evidence_excerpt": "excerpt",
                    "interpretation": "interp",
                    "confidence": "high",
                }
                for item in items
            ],
            "freeform_observations": [],
            "anchors": [],
            "open_threads": [],
        }
    )


async def _link_completion_criteria(conn, uids: list[str]) -> None:
    await conn.execute(
        "UPDATE exercises SET completion_criterion_uids_json = ? WHERE id ="
        " (SELECT exercise_id FROM sessions WHERE conv_id = 'conv-1')",
        (json.dumps(uids),),
    )
    await conn.commit()


async def _stored_outcome(conn) -> str | None:
    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    for event in events:
        outcome = event.source_json.get("exercise_outcome") if isinstance(event.source_json, dict) else None
        if isinstance(outcome, dict):
            return outcome.get("status")
    return None


async def test_criterion_linked_completion_all_partial_completes(
    make_summarizer, conn
) -> None:
    """Every selected criterion at ≥ partial ⇒ completed, deterministically —
    even when the LLM claimed the exercise was still in progress."""
    _, crit_a, crit_b = await _seed_exercise_with_criteria(conn)
    await _link_completion_criteria(conn, [crit_a.criterion_uid, crit_b.criterion_uid])
    response = _evidence_response(
        "in_progress",
        [
            {"uid": crit_a.criterion_uid, "status": "partial"},
            {"uid": crit_b.criterion_uid, "status": "mastered"},
        ],
    )
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    assert await _stored_outcome(conn) == "completed"


async def test_criterion_linked_completion_one_below_partial_incomplete(
    make_summarizer, conn
) -> None:
    _, crit_a, crit_b = await _seed_exercise_with_criteria(conn)
    await _link_completion_criteria(conn, [crit_a.criterion_uid, crit_b.criterion_uid])
    # crit_b only observed as `struggling` (rank 1 < partial) — not met.
    response = _evidence_response(
        "completed",
        [
            {"uid": crit_a.criterion_uid, "status": "mastered"},
            {"uid": crit_b.criterion_uid, "status": "struggling"},
        ],
    )
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    assert await _stored_outcome(conn) == "in_progress"


async def test_criterion_linked_completion_ignores_an_earlier_session(
    make_summarizer, conn
) -> None:
    """Completion is judged per attempt, not ratcheted across sessions.

    A student who demonstrated crit_a in an earlier session and only crit_b in
    this one has never shown both in a single attempt, so the exercise is not
    complete. Matches the hidden-test / predict-run / TA paths, which have
    always been scoped to the session being summarised.
    """
    _, crit_a, crit_b = await _seed_exercise_with_criteria(conn)
    await _link_completion_criteria(conn, [crit_a.criterion_uid, crit_b.criterion_uid])
    exercise_id = (
        await conn.execute_fetchall(
            "SELECT exercise_id FROM sessions WHERE conv_id = 'conv-1'"
        )
    )[0][0]
    # An earlier, separate attempt at the same exercise that met crit_a.
    await EvidenceRepository(conn).append_event(
        event_uid="ev_prior_attempt",
        user_id="alice",
        course_run_id=None,
        objective_id=None,
        criterion_id=crit_a.id,
        exercise_id=exercise_id,
        conv_id="conv-earlier",
        session_id="s-earlier",
        status="mastered",
        evidence_kind="objective_evidence",
        evidence_excerpt="earlier",
        interpretation="earlier",
        confidence="high",
        source_json={"pipeline": "learning_evidence"},
    )
    response = _evidence_response(
        "completed", [{"uid": crit_b.criterion_uid, "status": "mastered"}]
    )
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    assert await _stored_outcome(conn) == "in_progress"


async def test_criterion_linked_completion_counts_earlier_passes_of_the_same_session(
    make_summarizer, conn
) -> None:
    """Incremental re-summarisation of one session still accumulates within it."""
    _, crit_a, crit_b = await _seed_exercise_with_criteria(conn)
    await _link_completion_criteria(conn, [crit_a.criterion_uid, crit_b.criterion_uid])
    exercise_id = (
        await conn.execute_fetchall(
            "SELECT exercise_id FROM sessions WHERE conv_id = 'conv-1'"
        )
    )[0][0]
    await EvidenceRepository(conn).append_event(
        event_uid="ev_same_session",
        user_id="alice",
        course_run_id=None,
        objective_id=None,
        criterion_id=crit_a.id,
        exercise_id=exercise_id,
        conv_id="conv-1",
        session_id="s1",
        status="partial",
        evidence_kind="objective_evidence",
        evidence_excerpt="earlier pass",
        interpretation="earlier pass",
        confidence="high",
        source_json={"pipeline": "learning_evidence"},
    )
    response = _evidence_response(
        "in_progress", [{"uid": crit_b.criterion_uid, "status": "mastered"}]
    )
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    assert await _stored_outcome(conn) == "completed"


async def test_criterion_linked_completion_misconception_does_not_count(
    make_summarizer, conn
) -> None:
    _, crit_a, crit_b = await _seed_exercise_with_criteria(conn)
    await _link_completion_criteria(conn, [crit_a.criterion_uid, crit_b.criterion_uid])
    response = json.dumps(
        {
            "exercise_outcome": {"status": "completed", "rationale": "llm"},
            "objective_evidence": [
                {
                    "objective_slug": "recursion-base-case",
                    "criterion_uid": crit_a.criterion_uid,
                    "status": "mastered",
                    "evidence_kind": "student_statement",
                    "evidence_excerpt": "excerpt",
                    "interpretation": "interp",
                    "confidence": "high",
                }
            ],
            # crit_b appears only as a misconception (rank 1) — does not satisfy completion.
            "misconceptions": [
                {
                    "objective_slug": "recursion-base-case",
                    "criterion_uid": crit_b.criterion_uid,
                    "evidence_kind": "student_statement",
                    "evidence_excerpt": "wrong",
                    "interpretation": "held a wrong belief",
                    "confidence": "high",
                }
            ],
            "freeform_observations": [],
            "anchors": [],
            "open_threads": [],
        }
    )
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    assert await _stored_outcome(conn) == "in_progress"


async def test_criterion_linked_completion_accumulates_across_passes(
    make_summarizer, conn
) -> None:
    """Evidence from an earlier pass counts toward completion in a later pass."""
    _, crit_a, crit_b = await _seed_exercise_with_criteria(conn)
    await _link_completion_criteria(conn, [crit_a.criterion_uid, crit_b.criterion_uid])

    first = _evidence_response(
        "in_progress", [{"uid": crit_a.criterion_uid, "status": "mastered"}]
    )
    summarizer, _ = make_summarizer([first], full=True)
    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)
    assert await _stored_outcome(conn) == "in_progress"

    # A second pass supplies the remaining criterion; prior evidence still counts.
    second = _evidence_response(
        "in_progress", [{"uid": crit_b.criterion_uid, "status": "partial"}]
    )
    summarizer2, _ = make_summarizer([second], full=True)
    await summarizer2.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    latest = (await EvidenceRepository(conn).list_events(conv_id="conv-1"))[-1]
    assert latest.source_json["exercise_outcome"]["status"] == "completed"


async def test_legacy_exercise_without_linked_criteria_keeps_llm_outcome(
    make_summarizer, conn
) -> None:
    """With no completion criteria linked, the LLM's verdict is untouched by the
    deterministic path (here it stays `completed` because hidden tests pass)."""
    exercise_id = await _seed_evidence_exercise(conn)
    await EvidenceRepository(conn).create_hidden_test_run(
        run_uid="htr-pass2",
        conv_id="conv-1",
        exercise_id=exercise_id,
        user_id="alice",
        code_snapshot="def f(n): return n",
        test_code="assert f(0) == 0",
        stdout="ok",
        stderr="",
        exit_code=0,
        status="passed",
    )
    summarizer, _ = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    assert await _stored_outcome(conn) == "completed"


async def test_pair_coding_outcome_capped_to_in_progress_when_hidden_tests_fail(
    make_summarizer, conn
) -> None:
    """For coding exercises, `completed` requires hidden tests to pass; a failing
    run downgrades an LLM 'completed' verdict."""
    exercise_id = await _seed_evidence_exercise(conn)  # pair_coding with hidden tests
    await EvidenceRepository(conn).create_hidden_test_run(
        run_uid="htr-fail",
        conv_id="conv-1",
        exercise_id=exercise_id,
        user_id="alice",
        code_snapshot="def f(n): return n",
        test_code="assert f(0) == 0",
        stdout="",
        stderr="AssertionError",
        exit_code=1,
        status="failed",
    )
    summarizer, _ = make_summarizer([_EVIDENCE_RESPONSE], full=True)  # outcome=completed

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert events[0].source_json["exercise_outcome"]["status"] == "in_progress"


_PR_ITEMS = [
    {"item_uid": "i1", "language": "python", "code": "print(2 + 2)", "question": "What prints?"},
    {"item_uid": "i2", "language": "python", "code": "print([1, 2][3])", "question": ""},
]


async def _seed_predict_run_exercise(conn):
    """A predict_run exercise (two items) on a criteria-bearing objective."""
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_pr", template_id=None, slug="pr-course", title="PR Course"
    )
    module = await course_repo.create_module(
        module_uid="mod_pr", course_run_id=run.id, slug="pr", title="Predict Run"
    )
    objective = await course_repo.create_objective(
        objective_uid="obj_pr",
        course_run_id=run.id,
        module_id=module.id,
        slug="recursion-base-case",
        label="Recursion base cases",
        status="approved",
    )
    crit = await course_repo.create_criterion(
        objective.id, position=0, label="Predicts the output"
    )
    exercise = await ExerciseRepository(conn).create(
        kind="predict_run",
        title="Predict then run",
        course_run_id=run.id,
        module_id=module.id,
        objective_ids_json='["recursion-base-case"]',
        prediction_items_json=json.dumps(_PR_ITEMS),
    )
    await conn.execute(
        "UPDATE sessions SET kind = 'predict_run', exercise_id = ? WHERE conv_id = 'conv-1'",
        (exercise.id,),
    )
    await conn.commit()
    return objective, crit, exercise.id


def _pr_run_messages(*ran_uids: str) -> list[Message]:
    msgs = [Message(role="assistant", content="Ready to predict?", ts="t0")]
    for i, uid in enumerate(ran_uids):
        msgs.append(Message(role="user", content=f"[PREDICTION item-{uid}] my guess", ts=f"tp{i}"))
        msgs.append(Message(role="user", content=f"[RUN OUTPUT item-{uid}]\nactual output", ts=f"tr{i}"))
    return msgs


_PR_RESPONSE_IN_PROGRESS = json.dumps(
    {
        "exercise_outcome": {"status": "in_progress", "rationale": "llm verdict"},
        "objective_evidence": [
            {
                "objective_slug": "recursion-base-case",
                "status": "partial",
                "evidence_kind": "student_statement",
                "evidence_excerpt": "excerpt",
                "interpretation": "interp",
                "confidence": "medium",
            }
        ],
        "freeform_observations": [],
        "anchors": [],
        "open_threads": [],
    }
)


async def test_predict_run_all_items_run_completes_over_llm_in_progress(
    make_summarizer, conn
) -> None:
    """Every prediction item has a `[RUN OUTPUT item-N]` reveal ⇒ completed,
    deterministically, even though the LLM said in_progress."""
    await _seed_predict_run_exercise(conn)
    summarizer, _ = make_summarizer([_PR_RESPONSE_IN_PROGRESS], full=True)

    await summarizer.run_pipeline(
        "conv-1", "alice", "predict_run", _pr_run_messages("i1", "i2")
    )

    assert await _stored_outcome(conn) == "completed"


async def test_predict_run_one_item_unrun_stays_in_progress(
    make_summarizer, conn
) -> None:
    """A missing `[RUN OUTPUT]` for any item caps the outcome at in_progress,
    even when the LLM claimed completed."""
    await _seed_predict_run_exercise(conn)
    response = _PR_RESPONSE_IN_PROGRESS.replace('"in_progress"', '"completed"')
    summarizer, _ = make_summarizer([response], full=True)

    # Only i1 was run; i2 has no reveal.
    await summarizer.run_pipeline("conv-1", "alice", "predict_run", _pr_run_messages("i1"))

    assert await _stored_outcome(conn) == "in_progress"


async def test_predict_run_linked_completion_criteria_take_precedence(
    make_summarizer, conn
) -> None:
    """When completion criteria are linked, the session-06 criterion rule wins:
    all items run (would be `completed`) but an unmet criterion forces in_progress."""
    _objective, crit, _exercise_id = await _seed_predict_run_exercise(conn)
    await _link_completion_criteria(conn, [crit.criterion_uid])
    # Criterion only observed as `struggling` (rank 1 < partial) — not met.
    response = json.dumps(
        {
            "exercise_outcome": {"status": "completed", "rationale": "llm"},
            "objective_evidence": [
                {
                    "objective_slug": "recursion-base-case",
                    "criterion_uid": crit.criterion_uid,
                    "status": "struggling",
                    "evidence_kind": "student_statement",
                    "evidence_excerpt": "excerpt",
                    "interpretation": "interp",
                    "confidence": "high",
                }
            ],
            "freeform_observations": [],
            "anchors": [],
            "open_threads": [],
        }
    )
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline(
        "conv-1", "alice", "predict_run", _pr_run_messages("i1", "i2")
    )

    assert await _stored_outcome(conn) == "in_progress"


# ---------------------------------------------------------------------------
# ai_assisted_dev: completion survives having no objectives
# ---------------------------------------------------------------------------
#
# This kind is designed to stand outside the course's objective structure — the
# skill is verifying a tool you cannot read, which is week-one bash whatever the
# exercise is about. But the assessed verdict is read back off
# `source_json.exercise_outcome`, and until now only objective-evidence and
# TA-topic events carried it. An exercise targeting no objectives produced no
# events at all, so the card read "none" forever, even after every check passed.


async def _seed_aidev_exercise(conn, *, objectives: bool = False) -> int:
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_aidev", template_id=None, slug="aidev-course", title="AI Dev"
    )
    kwargs: dict = {}
    if objectives:
        module = await course_repo.create_module(
            module_uid="mod_aidev", course_run_id=run.id, slug="files", title="Files"
        )
        await course_repo.create_objective(
            objective_uid="obj_aidev",
            course_run_id=run.id,
            module_id=module.id,
            slug="recursion-base-case",
            label="Recursion base cases",
        )
        kwargs["objective_ids_json"] = '["recursion-base-case"]'
    exercise = await ExerciseRepository(conn).create(
        kind="ai_assisted_dev",
        title="Sequence stats",
        course_run_id=run.id,
        invocation_contract="seqstat <file>",
        hidden_checks_json=json.dumps([
            {"check_uid": "hc_1", "label": "empty file", "code": "seqstat e.fa"},
        ]),
        **kwargs,
    )
    await conn.execute(
        "UPDATE sessions SET kind = 'ai_assisted_dev', exercise_id = ? WHERE conv_id = 'conv-1'",
        (exercise.id,),
    )
    await conn.commit()
    return exercise.id


def _aidev_messages(marker: str) -> list[Message]:
    return [
        Message(role="user", content="Build me a tool.", ts="t1"),
        Message(role="assistant", content="Done.", ts="t2"),
        Message(role="user", content=marker, ts="t3"),
    ]


async def test_aidev_without_objectives_still_records_its_completion(
    make_summarizer, conn
) -> None:
    await _seed_aidev_exercise(conn)
    summarizer, _ = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline(
        "conv-1", "alice", "ai_assisted_dev", _aidev_messages("[CHECKS 3/3] all good"),
    )

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert len(events) == 1
    assert events[0].evidence_kind == "completion_signal"
    # Not linked to any objective or criterion: this says the tool works, not
    # that the student mastered anything, so the objective roll-up must ignore it.
    assert events[0].objective_id is None
    assert events[0].criterion_id is None
    assert await _stored_outcome(conn) == "completed"


async def test_aidev_without_objectives_records_an_unfinished_attempt_too(
    make_summarizer, conn
) -> None:
    """An absent event and an event saying 'not done' are different things: the
    card must show an unmet signal, not an absent one."""
    await _seed_aidev_exercise(conn)
    summarizer, _ = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline(
        "conv-1", "alice", "ai_assisted_dev", _aidev_messages("[CHECKS 1/3] not yet"),
    )

    assert await _stored_outcome(conn) == "in_progress"


async def test_aidev_with_objective_evidence_gets_no_extra_event(
    make_summarizer, conn
) -> None:
    """The fallback fills a gap; it must not double-count when the extractor
    already produced an event carrying the outcome."""
    await _seed_aidev_exercise(conn, objectives=True)
    summarizer, _ = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline(
        "conv-1", "alice", "ai_assisted_dev", _aidev_messages("[CHECKS 3/3] all good"),
    )

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert [e.evidence_kind for e in events] == ["student_statement"]
    assert await _stored_outcome(conn) == "completed"


async def _untarget_the_exercise(conn, *, hidden_tests: str | None) -> None:
    await conn.execute(
        "UPDATE exercises SET objective_ids_json = '[]', hidden_tests = ?",
        (hidden_tests,),
    )
    await conn.commit()


async def test_untargeted_pair_coding_still_records_its_completion(
    make_summarizer, conn
) -> None:
    """The ai_assisted_dev fallback, for every kind.

    An exercise may now target no objective at all. When its session also shows
    nothing against the observed scope, no event carried the outcome — so an
    untargeted pair-coding exercise whose hidden tests passed read "none" forever.
    """
    exercise_id = await _seed_evidence_exercise(conn)
    await _untarget_the_exercise(conn, hidden_tests="assert f(0) == 0")
    await EvidenceRepository(conn).create_hidden_test_run(
        run_uid="htr-untargeted",
        conv_id="conv-1",
        exercise_id=exercise_id,
        user_id="alice",
        code_snapshot="def f(n): return n",
        test_code="assert f(0) == 0",
        stdout="ok",
        stderr="",
        exit_code=0,
        status="passed",
    )
    completed_without_evidence = _NO_EVIDENCE_RESPONSE.replace(
        '"status":"insufficient_evidence","rationale":"No objective evidence."',
        '"status":"completed","rationale":"Tests pass."',
    )
    summarizer, _ = make_summarizer([completed_without_evidence], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert [e.evidence_kind for e in events] == ["completion_signal"]
    assert events[0].objective_id is None
    assert events[0].criterion_id is None
    assert events[0].status == "not_observed"
    assert await _stored_outcome(conn) == "completed"


async def test_untargeted_exercise_without_a_completion_definition_writes_nothing(
    make_summarizer, conn
) -> None:
    """With no hidden tests there is no deterministic verdict to carry, and the
    card reads not-applicable rather than an unanchored narrative."""
    await _seed_evidence_exercise(conn)
    await _untarget_the_exercise(conn, hidden_tests=None)
    summarizer, _ = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    assert await EvidenceRepository(conn).list_events(conv_id="conv-1") == []


async def test_pair_coding_outcome_completed_when_hidden_tests_pass(
    make_summarizer, conn
) -> None:
    exercise_id = await _seed_evidence_exercise(conn)
    await EvidenceRepository(conn).create_hidden_test_run(
        run_uid="htr-pass",
        conv_id="conv-1",
        exercise_id=exercise_id,
        user_id="alice",
        code_snapshot="def f(n): return n",
        test_code="assert f(0) == 0",
        stdout="ok",
        stderr="",
        exit_code=0,
        status="passed",
    )
    summarizer, _ = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert events[0].source_json["exercise_outcome"]["status"] == "completed"


async def test_exercise_criterion_selection_scopes_criteria_in_context(
    make_summarizer, conn
) -> None:
    """When an exercise selects a subset of an objective's criteria, only those
    criteria are fed to the extractor."""
    objective, crit_a, crit_b = await _seed_exercise_with_criteria(conn)
    # Select only crit_a for this exercise.
    await conn.execute(
        "UPDATE exercises SET objective_criteria_uids_json = ? WHERE id ="
        " (SELECT exercise_id FROM sessions WHERE conv_id = 'conv-1')",
        (json.dumps({"recursion-base-case": [crit_a.criterion_uid]}),),
    )
    await conn.commit()
    summarizer, llm = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    system = llm.calls[0]["system"]
    assert crit_a.criterion_uid in system
    assert crit_b.criterion_uid not in system


async def test_objective_context_includes_criterion_verb(make_summarizer, conn) -> None:
    """The grader's objective context carries each criterion's structured verb so it can
    apply the right evidence standard without re-deriving the class from label prose."""
    objective = (await _seed_exercise_with_criteria(conn))[0]
    # Give the objective's first criterion an explicit non-default verb.
    crit = (await CourseRepository(conn).list_criteria_for_objective(objective.id))[0]
    await CourseRepository(conn).update_criterion(crit.id, verb="identifies_locates")
    summarizer, llm = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    system = llm.calls[0]["system"]
    assert "identifies_locates" in system


async def test_run_pipeline_misconception_recorded_as_event_not_note(
    make_summarizer, conn
) -> None:
    """Misconceptions emitted in the dedicated array become open misconception
    events (the single source of truth) — never separate notes."""
    objective, _crit_a, _crit_b = await _seed_exercise_with_criteria(conn)
    response = json.dumps(
        {
            "exercise_outcome": {"status": "in_progress", "rationale": "ongoing"},
            "objective_evidence": [],
            "misconceptions": [
                {
                    "objective_slug": "recursion-base-case",
                    "criterion_uid": None,
                    "evidence_kind": "student_statement",
                    "evidence_excerpt": "Recursion always loops forever.",
                    "interpretation": "Off-rubric misconception about termination.",
                    "confidence": "medium",
                }
            ],
            "freeform_observations": [],
            "anchors": [],
            "open_threads": [],
        }
    )
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    repo = EvidenceRepository(conn)
    events = await repo.list_events(conv_id="conv-1")
    assert len(events) == 1
    assert events[0].status == "misconception"
    assert events[0].objective_id == objective.id
    assert events[0].criterion_id is None

    notes = await repo.list_learning_notes(user_id="alice", kind="misconception")
    assert notes == []
    open_mcs = await repo.list_open_misconceptions(user_id="alice")
    assert [m.event_uid for m in open_mcs] == [events[0].event_uid]


async def test_run_pipeline_free_floating_misconception_has_null_objective(
    make_summarizer, conn
) -> None:
    """A misconception that fits no in-scope objective is recorded free-floating
    (objective_id NULL); it blocks no objective but stays in the open view."""
    await _seed_exercise_with_criteria(conn)
    response = json.dumps(
        {
            "exercise_outcome": {"status": "in_progress", "rationale": "ongoing"},
            "objective_evidence": [],
            "misconceptions": [
                {
                    "objective_slug": None,
                    "criterion_uid": None,
                    "evidence_kind": "student_statement",
                    "evidence_excerpt": "Floats are exact.",
                    "interpretation": "Believes floating point is exact.",
                    "confidence": "medium",
                }
            ],
            "freeform_observations": [],
            "anchors": [],
            "open_threads": [],
        }
    )
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert len(events) == 1
    assert events[0].status == "misconception"
    assert events[0].objective_id is None


async def test_run_pipeline_resolves_open_misconception_idempotently(
    make_summarizer, conn
) -> None:
    """A resolution event references the open misconception's id, clears it from
    the open view, and is not re-appended on a summary re-run."""
    objective, _a, _b = await _seed_exercise_with_criteria(conn)
    repo = EvidenceRepository(conn)
    await repo.append_event(
        event_uid="mc-seed",
        user_id="alice",
        course_run_id=objective.course_run_id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id="conv-prior",
        session_id="s0",
        status="misconception",
        evidence_kind="student_statement",
        evidence_excerpt="Recursion never terminates.",
        interpretation="Thinks recursion never terminates.",
        confidence="high",
    )
    response = json.dumps(
        {
            "exercise_outcome": {"status": "completed", "rationale": "done"},
            "objective_evidence": [],
            "misconceptions": [],
            "resolved_misconceptions": [
                {
                    "misconception_id": "mc-seed",
                    "evidence_excerpt": "A base case stops the recursion.",
                    "interpretation": "Now explains termination correctly.",
                }
            ],
            "freeform_observations": [],
            "anchors": [],
            "open_threads": [],
        }
    )
    summarizer, _ = make_summarizer([response, response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    resolutions = [
        e for e in await repo.list_events(user_id="alice")
        if e.status == "misconception_resolved"
    ]
    assert len(resolutions) == 1
    assert resolutions[0].resolves_event_uid == "mc-seed"
    assert resolutions[0].objective_id == objective.id
    assert await repo.list_open_misconceptions(user_id="alice") == []

    # A re-run over the same conversation must not append a duplicate resolution.
    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)
    resolutions = [
        e for e in await repo.list_events(user_id="alice")
        if e.status == "misconception_resolved"
    ]
    assert len(resolutions) == 1


async def test_run_pipeline_feeds_prior_open_misconceptions_into_context(
    make_summarizer, conn
) -> None:
    """Open misconceptions for in-scope objectives are fed back so the extractor
    can reference one for resolution."""
    objective, _a, _b = await _seed_exercise_with_criteria(conn)
    repo = EvidenceRepository(conn)
    await repo.append_event(
        event_uid="mc-open",
        user_id="alice",
        course_run_id=objective.course_run_id,
        objective_id=objective.id,
        exercise_id=None,
        conv_id="conv-prior",
        session_id="s0",
        status="misconception",
        evidence_kind="student_statement",
        evidence_excerpt="ex",
        interpretation="Thinks the base case is optional.",
        confidence="high",
    )
    summarizer, llm = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    rendered = llm.calls[0]["system"]
    assert "prior_open_misconceptions" in rendered
    assert "mc-open" in rendered
    assert "Thinks the base case is optional." in rendered


async def test_run_pipeline_persists_anchors_and_threads_as_notes(
    make_summarizer, conn
) -> None:
    await _seed_exercise_with_criteria(conn)
    response = json.dumps(
        {
            "exercise_outcome": {"status": "completed", "rationale": "done"},
            "objective_evidence": [],
            "freeform_observations": [],
            "anchors": [{
                "body": "Knows Rust; responds well to ownership analogies.",
                "objective_slug": None,
                "evidence_excerpt": None,
            }],
            "open_threads": [{
                "body": "Wants to revisit tail recursion next session.",
                "objective_slug": None,
                "evidence_excerpt": None,
            }],
        }
    )
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    anchors = await EvidenceRepository(conn).list_learning_notes(user_id="alice", kind="anchor")
    threads = await EvidenceRepository(conn).list_learning_notes(user_id="alice", kind="open_thread")
    assert [n.body for n in anchors] == ["Knows Rust; responds well to ownership analogies."]
    assert [n.body for n in threads] == ["Wants to revisit tail recursion next session."]
    # Anchors are course-run scoped, not tied to an objective.
    assert anchors[0].objective_id is None
    assert anchors[0].course_run_id is not None


async def test_popup_is_never_summarised_on_its_own(make_summarizer, conn) -> None:
    """Refused at the summarizer, not only upstream: this is the layer that would
    write the evidence, and it would file it against the parent's exercise."""
    await _seed_evidence_exercise(conn)
    await _seed_popup_child_session(
        conn, conv_id="mentor-popup-1", parent_conv_id="conv-1"
    )
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("mentor-popup-1", "alice", "mentor", _MESSAGES)

    assert await EvidenceRepository(conn).list_events(conv_id="mentor-popup-1") == []
    assert llm.calls == []


async def test_orphan_popup_is_refused_too(make_summarizer, conn) -> None:
    await _seed_popup_child_session(
        conn, conv_id="mentor-orphan-2", parent_conv_id=None
    )
    summarizer, llm = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("mentor-orphan-2", "alice", "mentor", _MESSAGES)

    assert await EvidenceRepository(conn).list_events(conv_id="mentor-orphan-2") == []
    assert llm.calls == []


async def test_guided_item_in_a_session_with_popups_is_tagged_popup_assisted(
    make_summarizer, conn
) -> None:
    """Assistance is now a per-item judgement by a pass that saw both sides,
    rather than a blanket tag on every event from a popup's own pass."""
    await _seed_evidence_exercise(conn)
    await _seed_popup_child_session(
        conn, conv_id="mentor-popup-tag", parent_conv_id="conv-1"
    )
    await conn.execute(
        "INSERT INTO messages (conv_id, role, content, ts) VALUES"
        " ('mentor-popup-tag', 'assistant', 'The base case stops it.', 't1')"
    )
    await conn.commit()
    response = json.dumps({
        "exercise_outcome": {"status": "in_progress", "rationale": "ongoing"},
        "objective_evidence": [{
            "objective_slug": "recursion-base-case",
            "criterion_uid": None,
            "status": "mastered",
            "evidence_kind": "student_statement",
            "evidence_excerpt": "It stops at the base case.",
            "interpretation": "Restated what the popup mentor had just explained.",
            "confidence": "high",
            "guided": True,
        }],
        "freeform_observations": [], "anchors": [], "open_threads": [],
    })
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert [e.source_json["assistance_context"] for e in events] == ["mentor_popup"]


async def test_unguided_item_in_a_session_with_popups_is_not_tagged(
    make_summarizer, conn
) -> None:
    """A student who asked one unrelated question must not have the rest of their
    work discounted."""
    await _seed_evidence_exercise(conn)
    await _seed_popup_child_session(
        conn, conv_id="mentor-popup-untag", parent_conv_id="conv-1"
    )
    await conn.execute(
        "INSERT INTO messages (conv_id, role, content, ts) VALUES"
        " ('mentor-popup-untag', 'user', 'unrelated syntax question', 't1')"
    )
    await conn.commit()
    summarizer, _ = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert "assistance_context" not in events[0].source_json


async def test_run_pipeline_propagates_numeric_user_id_to_evidence_llm_call(
    make_summarizer, conn
) -> None:
    """When numeric_user_id is provided, it flows through to the LLM call for capping/tracking."""
    await _seed_evidence_exercise(conn)
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline(
        "conv-1", 42, "pair_coder", _MESSAGES
    )

    assert llm.calls[0]["kwargs"].get("user_id") == 42


async def test_run_pipeline_passes_numeric_user_id_to_llm(
    make_summarizer, conn
) -> None:
    """A1: the numeric user_id (the only identity now) flows to the LLM call."""
    await _seed_evidence_exercise(conn)
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", 7, "pair_coder", _MESSAGES)

    assert llm.calls[0]["kwargs"].get("user_id") == 7


async def test_ta_topic_completion_requires_each_component_resolved(
    make_summarizer, repo: ProfileRepository, conn
) -> None:
    await _seed_ta_evidence_exercise(conn)
    response = json.dumps(
        {
            "exercise_outcome": {
                "status": "completed",
                "rationale": "The response mentioned base cases.",
            },
            "objective_evidence": [],
            "freeform_observations": [],
            "anchors": [],
            "open_threads": [],
            "ta_topic_completion": [
                {
                    "topic_uid": "base-case",
                    "status": "complete",
                    "rationale": "The student addressed one point.",
                    "components": [
                        {
                            "component": "A base case stops recursive calls.",
                            "status": "addressed",
                            "evidence_excerpt": "The base case stops the calls.",
                            "interpretation": "The student stated the stopping role.",
                            "confidence": "high",
                        }
                    ],
                }
            ],
        }
    )
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "student", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert [event.status for event in events] == ["addressed", "unresolved"]
    assert events[1].source_json["ta_topic_status"] == "incomplete"
    assert events[1].source_json["exercise_outcome"]["status"] == "in_progress"
    summary = await repo.get_latest_session_summary_for_exercise("alice", events[0].exercise_id)
    assert summary is not None
    assert "- Status: in_progress" in summary


async def test_office_hours_session_scopes_extraction_to_its_topic(make_summarizer, conn) -> None:
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_scope", template_id=None, slug="scope-course", title="Scope"
    )
    module = await course_repo.create_module(
        module_uid="mod_scope", course_run_id=run.id, slug="m", title="M"
    )
    obj1 = await course_repo.create_objective(
        objective_uid="o1", course_run_id=run.id, module_id=module.id,
        slug="loops-impl", label="Loops", status="approved",
    )
    obj2 = await course_repo.create_objective(
        objective_uid="o2", course_run_id=run.id, module_id=module.id,
        slug="sorting", label="Sorting", status="approved",
    )
    crit_a = await course_repo.create_criterion(obj1.id, position=0, label="Writes a loop")
    await course_repo.create_criterion(obj1.id, position=1, label="Explains iteration")
    await course_repo.create_criterion(obj2.id, position=0, label="Sorts a list")
    ta_topics = [
        {
            "uid": "topic-a", "question": "Loops?",
            "objective_references": [
                {"objective_slug": "loops-impl", "criterion_uids": [crit_a.criterion_uid]}
            ],
            "expected_answers": ["a loop runs a block repeatedly"],
        },
        {
            "uid": "topic-b", "question": "Sorting?",
            "objective_references": [{"objective_slug": "sorting", "criterion_uids": []}],
            "expected_answers": ["sorting orders elements"],
        },
    ]
    exercise = await ExerciseRepository(conn).create(
        kind="ta_office_hours", title="OH", course_run_id=run.id, module_id=module.id,
        ta_topics_json=json.dumps(ta_topics),
        objective_ids_json='["loops-impl","sorting"]',
    )
    await conn.execute(
        "UPDATE sessions SET kind='student', exercise_id=?, topic_uid='topic-a' WHERE conv_id='conv-1'",
        (exercise.id,),
    )
    await conn.commit()

    response = json.dumps({
        "exercise_outcome": {"status": "in_progress", "rationale": "ongoing"},
        "objective_evidence": [],
        "freeform_observations": [], "anchors": [], "open_threads": [],
        "ta_topic_completion": [],
    })
    summarizer, _ = make_summarizer([response], full=True)
    await summarizer.run_pipeline("conv-1", "alice", "student", _MESSAGES)

    logs = await PipelineAuditRepository(conn).list_logs(
        pipeline_name="learning_evidence_extraction", conv_id="conv-1"
    )
    assert len(logs) == 1
    primary = logs[0].input_json["primary_objectives"]
    # Only this topic's objective is in scope (not the exercise-wide union), and its
    # criteria are narrowed to the topic's selection.
    assert [o["slug"] for o in primary] == ["loops-impl"]
    assert [c["criterion_uid"] for c in primary[0]["criteria"]] == [crit_a.criterion_uid]


async def test_office_hours_payload_scopes_ta_topics_to_session_topic(
    make_summarizer, conn
) -> None:
    """A per-topic office-hours session must not carry the exercise's *other*
    topics into the extractor payload: an unscoped ``ta_topics`` lets the model
    evaluate a never-discussed topic and drag a completed session to
    ``in_progress`` (or crash on empty excerpts). The scoped payload contains
    only the session's topic in both the top-level list and the exercise block."""
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_scope2", template_id=None, slug="scope2-course", title="Scope2"
    )
    module = await course_repo.create_module(
        module_uid="mod_scope2", course_run_id=run.id, slug="m", title="M"
    )
    obj1 = await course_repo.create_objective(
        objective_uid="o1b", course_run_id=run.id, module_id=module.id,
        slug="loops-impl", label="Loops", status="approved",
    )
    obj2 = await course_repo.create_objective(
        objective_uid="o2b", course_run_id=run.id, module_id=module.id,
        slug="sorting", label="Sorting", status="approved",
    )
    crit_a = await course_repo.create_criterion(obj1.id, position=0, label="Writes a loop")
    await course_repo.create_criterion(obj2.id, position=0, label="Sorts a list")
    ta_topics = [
        {
            "uid": "topic-a", "question": "Loops?",
            "objective_references": [
                {"objective_slug": "loops-impl", "criterion_uids": [crit_a.criterion_uid]}
            ],
            "expected_answers": ["a loop runs a block repeatedly"],
        },
        {
            "uid": "topic-b", "question": "Sorting?",
            "objective_references": [{"objective_slug": "sorting", "criterion_uids": []}],
            "expected_answers": ["sorting orders elements"],
        },
    ]
    exercise = await ExerciseRepository(conn).create(
        kind="ta_office_hours", title="OH", course_run_id=run.id, module_id=module.id,
        ta_topics_json=json.dumps(ta_topics),
        objective_ids_json='["loops-impl","sorting"]',
    )
    await conn.execute(
        "UPDATE sessions SET kind='student', exercise_id=?, topic_uid='topic-a' WHERE conv_id='conv-1'",
        (exercise.id,),
    )
    await conn.commit()

    # The model, seeing only topic-a, addresses it. The unscoped payload would
    # additionally expose topic-b (never discussed) and pull the outcome down.
    response = json.dumps({
        "exercise_outcome": {"status": "in_progress", "rationale": "ongoing"},
        "objective_evidence": [],
        "freeform_observations": [], "anchors": [], "open_threads": [],
        "ta_topic_completion": [
            {
                "topic_uid": "topic-a",
                "status": "complete",
                "rationale": "The student explained loops.",
                "components": [
                    {
                        "component": "a loop runs a block repeatedly",
                        "status": "addressed",
                        "evidence_excerpt": "A loop runs the body over and over.",
                        "interpretation": "The student stated the repetition role.",
                        "confidence": "high",
                    }
                ],
            }
        ],
    })
    summarizer, _ = make_summarizer([response], full=True)
    await summarizer.run_pipeline("conv-1", "alice", "student", _MESSAGES)

    logs = await PipelineAuditRepository(conn).list_logs(
        pipeline_name="learning_evidence_extraction", conv_id="conv-1"
    )
    assert len(logs) == 1
    input_json = logs[0].input_json
    assert [t["uid"] for t in input_json["ta_topics"]] == ["topic-a"]
    assert [t["uid"] for t in input_json["exercise"]["ta_topics"]] == ["topic-a"]

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    # Only topic-a's single expected answer is scored, and it is addressed, so the
    # office-hours roll-up promotes the outcome to completed.
    assert [event.status for event in events] == ["addressed"]
    assert events[0].source_json["exercise_outcome"]["status"] == "completed"


async def test_run_pipeline_audit_log_written_on_success(make_summarizer, conn) -> None:
    await _seed_evidence_exercise(conn)
    summarizer, _ = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    logs = await PipelineAuditRepository(conn).list_logs(
        pipeline_name="learning_evidence_extraction",
        conv_id="conv-1",
    )
    assert len(logs) == 1
    assert logs[0].status == "succeeded"
    assert logs[0].raw_output == _EVIDENCE_RESPONSE
    assert logs[0].input_json["completion_criteria"] == "Implement the function and explain the base case."
    assert logs[0].input_json["code_snapshot"]["content"].startswith("def f")
    assert logs[0].output_config_json is not None


async def test_run_pipeline_audit_log_written_on_invalid_output(make_summarizer, conn) -> None:
    await _seed_evidence_exercise(conn)
    summarizer, _ = make_summarizer(['{"objective_evidence": []}'], full=True)

    with pytest.raises(ValueError):
        await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    logs = await PipelineAuditRepository(conn).list_logs(
        pipeline_name="learning_evidence_extraction",
        conv_id="conv-1",
    )
    assert len(logs) == 1
    assert logs[0].status == "failed"
    assert "validation failed" in logs[0].validation_error


async def test_run_pipeline_appends_evidence_on_rerun(make_summarizer, conn) -> None:
    await _seed_evidence_exercise(conn)
    summarizer, _ = make_summarizer([_EVIDENCE_RESPONSE, _EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)
    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    events = await EvidenceRepository(conn).list_events(conv_id="conv-1")
    assert len(events) == 2
    assert events[0].event_uid != events[1].event_uid


async def test_run_pipeline_includes_scenario_description(make_summarizer, conn) -> None:
    await _seed_evidence_exercise(conn)
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "student", _MESSAGES)

    assert "teaching assistant" in llm.calls[0]["system"].lower()


async def test_run_pipeline_renders_prior_events_in_extraction_context(
    make_summarizer, conn
) -> None:
    """When prior_events is supplied, the rendered prompt surfaces them.

    Subsequent (incremental) summarisation passes need the extractor LLM to
    know which evidence has already been captured for the session, so it
    can focus on net-new signal rather than re-emitting old observations.
    """
    await _seed_evidence_exercise(conn)
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    prior_events = [
        {
            "objective_slug": "recursion-base-case",
            "status": "partial",
            "evidence_excerpt": "I'm starting to see how the call stack works.",
            "interpretation": "Earlier pass captured partial uptake.",
            "confidence": "medium",
            "created_at": "2026-01-01T00:00:00",
        }
    ]

    await summarizer.run_pipeline(
        "conv-1", "alice", "pair_coder", _MESSAGES,
        prior_events=prior_events,
    )

    rendered = llm.calls[0]["system"]
    assert "prior_events" in rendered
    assert "I'm starting to see how the call stack works." in rendered


async def test_run_pipeline_omits_prior_events_block_when_none(
    make_summarizer, conn
) -> None:
    """When no prior_events are supplied, the context still renders fine."""
    await _seed_evidence_exercise(conn)
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    rendered = llm.calls[0]["system"]
    # The prior_events key is present (as an empty list) so the prompt is
    # uniform across first and subsequent passes.
    assert '"prior_events": []' in rendered


async def test_parent_pass_splices_popup_turns_into_the_transcript(
    make_summarizer, conn
) -> None:
    """The whole point of folding the popup in: one pass sees the help and the
    work it fed into, in the order they happened, and can tell the mentor from
    the exercise's own persona."""
    await _seed_evidence_exercise(conn)
    await _seed_popup_child_session(
        conn, conv_id="mentor-popup-splice", parent_conv_id="conv-1"
    )
    await conn.execute(
        "INSERT INTO messages (conv_id, role, content, ts) VALUES"
        " ('mentor-popup-splice', 'user', 'What is a base case?', '2024-01-01T00:00:30'),"
        " ('mentor-popup-splice', 'assistant', 'It is where recursion stops.',"
        "  '2024-01-01T00:00:40')"
    )
    await conn.commit()
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _SPLICE_MESSAGES)

    # Read the transcript field itself: the prompt's own instructions quote the
    # popup markers, so searching the whole rendered system prompt proves nothing.
    logs = await PipelineAuditRepository(conn).list_logs(
        pipeline_name="learning_evidence_extraction", conv_id="conv-1"
    )
    transcript = logs[0].input_json["transcript"]
    assert "AI MENTOR (helping on request): It is where recursion stops." in transcript
    assert '"has_popup_segments": true' in llm.calls[0]["system"]
    # Spliced by time, not appended: the popup sits between the two exercise turns.
    before = transcript.index("What is recursion?")
    popup = transcript.index("BEGIN MENTOR POPUP")
    end = transcript.index("END MENTOR POPUP")
    after = transcript.index("A function calling itself.")
    assert before < popup < end < after


async def test_parent_pass_without_popups_says_so(make_summarizer, conn) -> None:
    await _seed_evidence_exercise(conn)
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    logs = await PipelineAuditRepository(conn).list_logs(
        pipeline_name="learning_evidence_extraction", conv_id="conv-1"
    )
    assert "MENTOR POPUP" not in logs[0].input_json["transcript"]
    assert '"has_popup_segments": false' in llm.calls[0]["system"]


async def test_popup_turns_from_another_parent_are_not_spliced_in(
    make_summarizer, conn
) -> None:
    await _seed_evidence_exercise(conn)
    await conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at)"
        " VALUES ('conv-other', 'student', 'alice', '2024-01-01T00:00:00')"
    )
    await _seed_popup_child_session(
        conn, conv_id="mentor-popup-elsewhere", parent_conv_id="conv-other"
    )
    await conn.execute(
        "INSERT INTO messages (conv_id, role, content, ts) VALUES"
        " ('mentor-popup-elsewhere', 'user', 'someone elses question', 't1')"
    )
    await conn.commit()
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    logs = await PipelineAuditRepository(conn).list_logs(
        pipeline_name="learning_evidence_extraction", conv_id="conv-1"
    )
    assert "someone elses question" not in logs[0].input_json["transcript"]
    assert '"has_popup_segments": false' in llm.calls[0]["system"]


async def test_format_transcript_produces_role_colon_content() -> None:
    msgs = [
        Message(role="user", content="hello", ts="t1"),
        Message(role="assistant", content="hi", ts="t2"),
    ]
    result = Summarizer._format_transcript(msgs)
    assert result == "HUMAN USER: hello\n\nAI PERSONA: hi"


# ---------------------------------------------------------------------------
# Model selection: deployment-wide tier, with an optional constructor pin
# ---------------------------------------------------------------------------


async def test_summarizer_uses_tier_model_by_default(
    make_summarizer, repo: ProfileRepository, conn
) -> None:
    """Unpinned, the summarizer records/passes the LLMService tier-resolved model."""
    await _seed_evidence_exercise(conn)
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)
    summarizer._model = None  # no exact-model pin → use the deployment tier

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)
    assert llm.calls[0]["kwargs"]["model"] == "tier-model"


async def test_summarizer_constructor_model_pins_exact_model(
    make_summarizer, repo: ProfileRepository, conn
) -> None:
    """An explicit constructor model pins that exact id, bypassing the tier."""
    await _seed_evidence_exercise(conn)
    summarizer, llm = make_summarizer([_EVIDENCE_RESPONSE], full=True)
    summarizer._model = "pinned-model"

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)
    assert llm.calls[0]["kwargs"]["model"] == "pinned-model"


# ---------------------------------------------------------------------------
# ai_assisted_dev: what the extractor is given to read the experiments with
# ---------------------------------------------------------------------------
#
# The evidence in this kind is the probe sequence — a hypothesis turned into
# bash, and the output that answered it. Reading it needs the invocation
# contract (was the probe even well-formed?) and the decision points the brief
# leaves open (which concept was the student circling?). It does not need the
# tool's source, which the student never saw and which only says how a bug is
# implemented.


def _aidev_turn(message: str, *, code: str | None = None, log: list | None = None) -> str:
    """The persona's stored turn: raw JSON, exactly as the LLM wrote it."""
    payload: dict = {"response_message": message}
    if code is not None:
        payload["code"] = {"language": "python", "content": code}
    if log is not None:
        payload["decision_log"] = log
    return json.dumps(payload)


async def _seed_probe_runs(conn, exercise_id: int) -> None:
    evidence = EvidenceRepository(conn)
    for script, stdout in [
        ("seqstat in.fa", "3 sequences"),
        ("printf 'a\\n\\nb\\n' > b.fa; seqstat b.fa", "3 sequences"),
    ]:
        await evidence.create_probe_run(
            conv_id="conv-1", exercise_id=exercise_id, user_id="alice",
            script=script, args="", exit_code=0, stdout=stdout, stderr="",
        )


_CONTEXT_MARKER = "Session extraction context:"


def _input_json(llm) -> dict:
    """The context block the rendered prompt carries.

    Anchored on the marker the payload actually follows rather than the first
    brace in the prompt: the prompt body legitimately contains braces of its own
    (shell examples like `${sample}_out.txt` in the verb-standards fragment), and
    a bare brace scan happily returns one of those as the "payload".
    """
    system = llm.calls[-1]["system"]
    start = system.index("{", system.rindex(_CONTEXT_MARKER))
    depth, end = 0, start
    for i, ch in enumerate(system[start:], start):
        depth += (ch == "{") - (ch == "}")
        if depth == 0:
            end = i + 1
            break
    return json.loads(system[start:end])


async def test_probe_runs_reach_the_extractor_in_order(make_summarizer, conn) -> None:
    """Without these the extractor sees a chat transcript with the experiments
    cut out — which is the whole exercise."""
    exercise_id = await _seed_aidev_exercise(conn)
    await _seed_probe_runs(conn, exercise_id)
    summarizer, llm = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline(
        "conv-1", "alice", "ai_assisted_dev", _aidev_messages("[CHECKS 1/1] ok"),
    )

    probes = _input_json(llm)["probe_runs"]
    assert [p["seq"] for p in probes] == [1, 2]
    assert probes[0]["script"] == "seqstat in.fa"
    assert probes[1]["stdout"] == "3 sequences"


async def test_a_repeated_probe_reads_as_a_repeat(make_summarizer, conn) -> None:
    """The pointer is not expanded for the prompt: "ran the same probe again"
    is itself a fact about how the student worked, and expanding it would also
    pay for the duplicate twice."""
    exercise_id = await _seed_aidev_exercise(conn)
    evidence = EvidenceRepository(conn)
    for _ in range(2):
        await evidence.create_probe_run(
            conv_id="conv-1", exercise_id=exercise_id, user_id="alice",
            script="seqstat in.fa", args="", exit_code=0, stdout="3", stderr="",
        )
    summarizer, llm = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline(
        "conv-1", "alice", "ai_assisted_dev", _aidev_messages("[CHECKS 1/1] ok"),
    )

    probes = _input_json(llm)["probe_runs"]
    assert probes[1]["repeats_previous"] is True
    assert "script" not in probes[1]


async def test_contract_and_decision_points_reach_the_extractor(
    make_summarizer, conn
) -> None:
    """The contract says whether a probe was well-formed; the decision points
    say which concept the exercise deliberately left open for the student to
    discover by experiment."""
    await _seed_aidev_exercise(conn)
    await conn.execute(
        "UPDATE exercises SET decision_points_json = ?",
        (json.dumps([{"point_uid": "dp_blank", "text": "What counts as a blank line?"}]),),
    )
    await conn.commit()
    summarizer, llm = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    await summarizer.run_pipeline(
        "conv-1", "alice", "ai_assisted_dev", _aidev_messages("[CHECKS 1/1] ok"),
    )

    exercise = _input_json(llm)["exercise"]
    assert exercise["invocation_contract"] == "seqstat <file>"
    assert exercise["decision_points"][0]["text"] == "What counts as a blank line?"


async def test_the_personas_decision_log_reaches_the_extractor(
    make_summarizer, conn
) -> None:
    """Which cheap resolution the persona actually chose is a runtime fact the
    point text cannot carry, and it is what a student's instruction had to pin
    down."""
    await _seed_aidev_exercise(conn)
    summarizer, llm = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    messages = [
        Message(role="user", content="Count sequences in the file.", ts="t1"),
        Message(role="assistant", ts="t2", content=_aidev_turn(
            "Built it.",
            code="SECRET_IMPLEMENTATION",
            log=[{"point_uid": "dp_blank", "pinned_by_student": False,
                  "choice": "blank lines counted as sequences"}],
        )),
    ]
    await summarizer.run_pipeline("conv-1", "alice", "ai_assisted_dev", messages)

    log = _input_json(llm)["decision_log"]
    assert log[0]["point_uid"] == "dp_blank"
    assert log[0]["pinned_by_student"] is False


async def test_the_tool_source_is_kept_out_of_the_transcript(
    make_summarizer, conn
) -> None:
    """The persona's turn is stored as raw JSON because the LLM must see its own
    reply verbatim, so the tool's source was reaching the extractor by accident.
    The student never saw it, it is never USER evidence, and it is the largest
    block in the transcript."""
    await _seed_aidev_exercise(conn)
    summarizer, llm = make_summarizer([_NO_EVIDENCE_RESPONSE], full=True)

    messages = [
        Message(role="user", content="Count sequences.", ts="t1"),
        Message(role="assistant", ts="t2", content=_aidev_turn(
            "Built it.", code="SECRET_IMPLEMENTATION", log=[],
        )),
    ]
    await summarizer.run_pipeline("conv-1", "alice", "ai_assisted_dev", messages)

    transcript = _input_json(llm)["transcript"]
    assert "SECRET_IMPLEMENTATION" not in transcript
    assert "Built it." in transcript, "the persona's actual words must survive"


async def test_guided_evidence_is_tagged_as_assisted(make_summarizer, conn) -> None:
    """`guided` marks a demonstration the mentor scaffolded in the same exchange.
    `LearningStateService` reads the tag it produces to cap mastery at partial —
    which it could never do while the output schema forbade the field."""
    exercise_id = await _seed_evidence_exercise(conn)
    # A mentor chat opened from an exercise the student shared, so the rubric in
    # scope is that exercise's.
    await conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('mentor-standalone-1', 'mentor_standalone', 'alice', ?, '2024-01-01T00:00:00')",
        (exercise_id,),
    )
    await conn.commit()
    response = json.dumps({
        "exercise_outcome": {"status": "insufficient_evidence", "rationale": "chat"},
        "objective_evidence": [{
            "objective_slug": "recursion-base-case",
            "criterion_uid": None,
            "status": "mastered",
            "evidence_kind": "student_statement",
            "evidence_excerpt": "So it stops when n reaches zero.",
            "interpretation": "Restated the base case right after the mentor explained it.",
            "confidence": "high",
            "guided": True,
        }],
        "freeform_observations": [], "anchors": [], "open_threads": [],
    })
    summarizer, _ = make_summarizer([response], full=True)

    await summarizer.run_pipeline(
        "mentor-standalone-1", "alice", "mentor_standalone", _MESSAGES
    )

    events = await EvidenceRepository(conn).list_events(conv_id="mentor-standalone-1")
    assert len(events) == 1
    assert events[0].source_json["assistance_context"] == "mentor_standalone"


# ---------------------------------------------------------------------------
# render_markdown_debug_summary
# ---------------------------------------------------------------------------


def _extracted(**overrides):
    """An `ExtractedLearningEvidence` with only the required fields filled."""
    from mira.summarization.summarizer import (
        ExtractedExerciseOutcome,
        ExtractedLearningEvidence,
    )

    return ExtractedLearningEvidence(
        exercise_outcome=ExtractedExerciseOutcome(status="completed", rationale="Done."),
        objective_evidence=[],
        **overrides,
    )


def test_debug_summary_renders_misconceptions() -> None:
    """The misconception ledger is what reporting counts from, so a manager who
    opens the evidence behind a misconception must find it in the summary."""
    from mira.summarization.summarizer import ExtractedMisconception

    summary = Summarizer.render_markdown_debug_summary(
        extracted=_extracted(
            misconceptions=[
                ExtractedMisconception(
                    objective_slug="file-permissions",
                    evidence_kind="student_statement",
                    evidence_excerpt="chmod -x the_script.sh",
                    interpretation="Believed `-x` grants execute permission.",
                    confidence="high",
                )
            ]
        ),
        session_id="s1",
    )

    assert "## Misconceptions" in summary
    assert "`file-permissions`" in summary
    assert "chmod -x the_script.sh" in summary
    assert "Believed `-x` grants execute permission." in summary
    assert "Confidence: high" in summary


def test_debug_summary_marks_a_misconception_with_no_objective() -> None:
    """A free-floating misconception fits no in-scope objective; it still has to
    be visible, and visibly unattached rather than silently attributed."""
    from mira.summarization.summarizer import ExtractedMisconception

    summary = Summarizer.render_markdown_debug_summary(
        extracted=_extracted(
            misconceptions=[
                ExtractedMisconception(
                    objective_slug=None,
                    evidence_kind="student_statement",
                    evidence_excerpt="2>&1 >file sends stderr to the file",
                    interpretation="Believed redirection order does not matter.",
                    confidence="medium",
                )
            ]
        ),
        session_id="s1",
    )

    assert "## Misconceptions" in summary
    assert "not linked to an objective" in summary
    assert "Believed redirection order does not matter." in summary


def test_debug_summary_renders_resolved_misconceptions() -> None:
    from mira.summarization.summarizer import ExtractedMisconceptionResolution

    summary = Summarizer.render_markdown_debug_summary(
        extracted=_extracted(
            resolved_misconceptions=[
                ExtractedMisconceptionResolution(
                    misconception_id="ev_abc123",
                    evidence_excerpt="I was wrong, +x is the one that adds it.",
                    interpretation="Student corrected the earlier belief.",
                )
            ]
        ),
        session_id="s1",
    )

    assert "## Resolved Misconceptions" in summary
    assert "ev_abc123" in summary
    assert "Student corrected the earlier belief." in summary


def test_debug_summary_omits_misconception_sections_when_there_are_none() -> None:
    """Most sessions produce no misconceptions; an empty ledger says nothing a
    manager needs, and every empty heading dilutes the ones that carry content."""
    summary = Summarizer.render_markdown_debug_summary(extracted=_extracted(), session_id="s1")

    assert "## Misconceptions" not in summary
    assert "## Resolved Misconceptions" not in summary


@pytest.mark.parametrize("persona_name", [None, "pair_coder", "predict_run", "mentor_standalone"])
def test_debug_summary_omits_ta_topic_completion_outside_office_hours(persona_name) -> None:
    """Topic completion is an office-hours mechanism; every other kind was printing
    an empty heading for something its sessions cannot have."""
    summary = Summarizer.render_markdown_debug_summary(
        extracted=_extracted(), session_id="s1", persona_name=persona_name
    )

    assert "## TA Topic Completion" not in summary


def test_debug_summary_keeps_an_empty_ta_section_for_office_hours() -> None:
    """In an office-hours summary the absence is the finding — the topic's expected
    answers went unevaluated — so the heading stays and says so."""
    summary = Summarizer.render_markdown_debug_summary(
        extracted=_extracted(), session_id="s1", persona_name="student"
    )

    assert "## TA Topic Completion" in summary
    assert summary.rstrip().endswith("- None.")


def test_debug_summary_keeps_ta_topic_completion_when_populated() -> None:
    from mira.summarization.summarizer import (
        ExtractedTaTopicCompletion,
        ExtractedTaTopicComponentCompletion,
    )

    summary = Summarizer.render_markdown_debug_summary(
        extracted=_extracted(
            ta_topic_completion=[
                ExtractedTaTopicCompletion(
                    topic_uid="t1",
                    status="complete",
                    rationale="Every expected answer was addressed.",
                    components=[
                        ExtractedTaTopicComponentCompletion(
                            component="`int`s are whole numbers.",
                            status="addressed",
                            evidence_excerpt="ints have no decimal part",
                            interpretation="Covered.",
                            confidence="high",
                        )
                    ],
                )
            ]
        ),
        session_id="s1",
    )

    assert "## TA Topic Completion" in summary
    assert "`t1`: complete" in summary
    assert "addressed: `int`s are whole numbers." in summary


def test_debug_summary_never_drops_populated_ta_completion() -> None:
    """The kind gate suppresses an empty heading, not content. `_normalize_ta_topic_completion`
    leaves topics untouched when the exercise configures none, so a stray entry on a
    non-office-hours session must still be visible rather than silently discarded."""
    from mira.summarization.summarizer import (
        ExtractedTaTopicCompletion,
        ExtractedTaTopicComponentCompletion,
    )

    summary = Summarizer.render_markdown_debug_summary(
        extracted=_extracted(
            ta_topic_completion=[
                ExtractedTaTopicCompletion(
                    topic_uid="stray",
                    status="complete",
                    rationale="Emitted where no topics are configured.",
                    components=[
                        ExtractedTaTopicComponentCompletion(
                            component="something",
                            status="addressed",
                            evidence_excerpt="x",
                            interpretation="y",
                            confidence="low",
                        )
                    ],
                )
            ]
        ),
        session_id="s1",
        persona_name="pair_coder",
    )

    assert "## TA Topic Completion" in summary
    assert "`stray`: complete" in summary
