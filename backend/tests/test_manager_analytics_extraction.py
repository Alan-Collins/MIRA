"""Tests for manager analytics extraction in the summarization pipeline."""

from __future__ import annotations

import json
from pathlib import Path

import aiosqlite
import pytest

from mira.storage.base import Message
from mira.storage.config_repository import ConfigRepository
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.manager_analytics_repository import ManagerAnalyticsRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SCHEMA_PATH
from mira.summarization.summarizer import Summarizer

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "test.sqlite") as db:
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        await db.executescript(schema)
        await db.execute(
            "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at) VALUES "
            "('student-1', 'student', 'alice', 11, '2024-01-01T00:00:00+00:00'),"
            "('pair-1', 'pair_coder', 'alice', 12, '2024-01-01T00:00:00+00:00'),"
            "('mentor-standalone-1', 'mentor_standalone', 'alice', NULL, '2024-01-01T00:00:00+00:00'),"
            "('mentor-1', 'mentor', 'alice', NULL, '2024-01-01T00:00:00+00:00')"
        )
        await db.commit()
        yield db


@pytest.fixture
def profile_repo(conn) -> ProfileRepository:
    return ProfileRepository(conn)


@pytest.fixture
def manager_repo(conn) -> ManagerAnalyticsRepository:
    return ManagerAnalyticsRepository(conn)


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


_MESSAGES = [
    Message(role="user", content="I still don't get recursion.", ts="t1"),
    Message(role="assistant", content="Let's work through the base case again.", ts="t2"),
    Message(role="user", content="I think I can trace it now.", ts="t3"),
]

_SESSION_SUMMARY = "CONCEPT MAP\nrecursion: [PARTIAL: base case reasoning]"
_UNIFIED = "CONCEPT MAP\nrecursion: [PARTIAL: unified]"
_SCREEN_SAFE = '{"is_safe": true, "reason": ""}'
_EVIDENCE_RESPONSE = (
    '{"exercise_outcome":{"status":"in_progress","rationale":"The student was still working."},'
    '"objective_evidence":[{"objective_slug":"recursion-base-case","status":"partial",'
    '"evidence_kind":"student_statement","evidence_excerpt":"I think I can trace it now.",'
    '"interpretation":"Student showed partial uptake.","confidence":"medium"}],'
    '"freeform_observations":[],"anchors":[],"open_threads":[]}'
)


async def _seed_course_exercise(conn, exercise_id: int) -> None:
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid=f"run_{exercise_id}",
        template_id=None,
        slug=f"intro-python-{exercise_id}",
        title="Intro Python",
    )
    module = await course_repo.create_module(
        module_uid=f"mod_{exercise_id}",
        course_run_id=run.id,
        slug="recursion",
        title="Recursion",
    )
    await course_repo.create_objective(
        objective_uid=f"obj_{exercise_id}",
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
    )
    await conn.execute("UPDATE exercises SET id = ? WHERE id = ?", (exercise_id, exercise.id))
    await conn.commit()


def _manager_response(conv_id: str) -> str:
    return json.dumps(
        {
            "exercise_outcome": {
                "status": "in_progress",
                "rationale": "The student was still working through the concept.",
            },
            "effectiveness": {
                "rating": "mixed",
                "rationale": "Some improvement appeared, but the confusion was not fully resolved.",
            },
            "difficulty_topics": [
                {
                    "topic": "recursion",
                    "evidence_excerpt": "I still don't get recursion.",
                }
            ],
            "topic_progress": [
                {
                    "topic": "recursion",
                    "initial_state": "struggling",
                    "end_state": "partial",
                    "improvement": "some",
                    "evidence_excerpt": "I think I can trace it now.",
                }
            ],
            "concerns": [
                {
                    "category": "self_doubt",
                    "severity": "medium",
                    "description": "The student expressed uncertainty about their understanding.",
                    "evidence_excerpt": "I still don't get recursion.",
                }
            ],
            "support_recommendations": [
                {
                    "topic": "recursion",
                    "recommendation": "Review base case tracing.",
                    "evidence_excerpt": "I still don't get recursion.",
                }
            ],
            "engagement_signals": {
                "level": "mixed",
                "rationale": "The student stayed engaged but continued to report confusion.",
            },
            "concern_flags": [
                {
                    "conv_id": conv_id,
                    "category": "self_doubt",
                    "severity": "medium",
                    "description": "The student expressed uncertainty about their understanding.",
                    "evidence_excerpt": "I still don't get recursion.",
                }
            ],
            "concern_events": [
                {
                    "event_type": "opened",
                    "category": "self_doubt",
                    "topic": "recursion",
                    "severity": "medium",
                    "description": "The student expressed uncertainty about their understanding.",
                    "evidence_excerpt": "I still don't get recursion.",
                }
            ],
        }
    )


def _make_summarizer(
    profile_repo: ProfileRepository,
    manager_repo: ManagerAnalyticsRepository,
    conn,
    responses: list[str],
    config_repo: ConfigRepository | None = None,
) -> tuple[Summarizer, MockLLM]:
    llm = MockLLM(responses)
    summarizer = Summarizer(
        llm=llm,
        profile_repo=profile_repo,
        manager_analytics_repo=manager_repo,
        evidence_repo=EvidenceRepository(conn),
        exercise_repo=ExerciseRepository(conn),
        course_repo=CourseRepository(conn),
        audit_repo=PipelineAuditRepository(conn),
        prompts_dir=PROMPTS_DIR,
        config_repo=config_repo,
    )
    return summarizer, llm


@pytest.mark.parametrize(
    ("conv_id", "persona_name", "exercise_id"),
    [
        ("student-1", "student", 11),
        ("pair-1", "pair_coder", 12),
        ("mentor-standalone-1", "mentor_standalone", None),
    ],
)
async def test_manager_extractor_runs_for_each_eligible_kind(
    profile_repo: ProfileRepository,
    manager_repo: ManagerAnalyticsRepository,
    conn,
    conv_id: str,
    persona_name: str,
    exercise_id: int | None,
) -> None:
    if exercise_id is not None:
        await _seed_course_exercise(conn, exercise_id)
    evidence_response = _EVIDENCE_RESPONSE if exercise_id is not None else (
        '{"exercise_outcome":{"status":"not_applicable","rationale":"No exercise."},'
        '"objective_evidence":[],"freeform_observations":[],"anchors":[],"open_threads":[]}'
    )
    summarizer, llm = _make_summarizer(
        profile_repo,
        manager_repo,
        conn,
        [evidence_response, _manager_response(conv_id)],
    )

    await summarizer.run_pipeline(conv_id, "alice", persona_name, _MESSAGES)

    insight = await manager_repo.get_session_insight(conv_id)
    assert insight is not None
    assert insight.conv_id == conv_id
    assert insight.user_id == "alice"
    assert insight.session_kind == persona_name
    assert insight.exercise_id == exercise_id
    assert insight.summary_text.startswith("# Learning Evidence Debug Summary")
    assert insight.difficulty_topics == [
        {"topic": "recursion", "evidence_excerpt": "I still don't get recursion."}
    ]
    assert insight.topic_progress == [
        {
            "topic": "recursion",
            "initial_state": "struggling",
            "end_state": "partial",
            "improvement": "some",
            "evidence_excerpt": "I think I can trace it now.",
        }
    ]
    assert insight.support_recommendations == [
        {
            "topic": "recursion",
            "recommendation": "Review base case tracing.",
            "evidence_excerpt": "I still don't get recursion.",
        }
    ]
    assert insight.extraction_version == 2
    assert insight.concerns == [
        {
            "category": "self_doubt",
            "severity": "medium",
            "description": "The student expressed uncertainty about their understanding.",
            "evidence_excerpt": "I still don't get recursion.",
        }
    ]

    flags = await manager_repo.get_concern_flags(conv_id)
    assert len(flags) == 1
    assert flags[0].conv_id == conv_id
    assert flags[0].exercise_id == exercise_id
    assert flags[0].evidence_excerpt == "I still don't get recursion."

    manager_call = llm.calls[1]
    assert manager_call["kwargs"]["label"] == f"manager_analytics:{persona_name}"
    assert "scenario_context:" in manager_call["system"]
    if persona_name == "student":
        assert "HUMAN USER is playing the role of a teaching assistant" in manager_call["system"]
    assert "AI PERSONA statements, questions, code, errors, or discoveries are not evidence" in manager_call["system"]
    assert "Do not use AI PERSONA text as the end-state evidence in `topic_progress`" in manager_call["system"]
    assert "Do not mark `improvement` as `some` or `mastered` solely because code output" in manager_call["system"]
    assert "output_config" in manager_call["kwargs"]
    assert manager_call["kwargs"].get("cache", False) is False


async def test_concern_flags_persist_conv_id_and_evidence_excerpt(
    profile_repo: ProfileRepository,
    manager_repo: ManagerAnalyticsRepository,
    conn,
) -> None:
    await _seed_course_exercise(conn, 11)
    summarizer, _ = _make_summarizer(
        profile_repo,
        manager_repo,
        conn,
        [_EVIDENCE_RESPONSE, _manager_response("student-1")],
    )

    await summarizer.run_pipeline("student-1", "alice", "student", _MESSAGES)

    flags = await manager_repo.get_concern_flags("student-1")
    assert [(flag.conv_id, flag.evidence_excerpt) for flag in flags] == [
        ("student-1", "I still don't get recursion.")
    ]


async def test_manager_analytics_skipped_when_pipeline_disabled_by_default(
    profile_repo: ProfileRepository,
    manager_repo: ManagerAnalyticsRepository,
    conn,
) -> None:
    await _seed_course_exercise(conn, 11)
    # A wired config repo with the key absent → default-off: the manager
    # analytics branch must not run, and no manager LLM call is made.
    config_repo = ConfigRepository(conn)
    summarizer, llm = _make_summarizer(
        profile_repo,
        manager_repo,
        conn,
        [_EVIDENCE_RESPONSE],
        config_repo=config_repo,
    )

    await summarizer.run_pipeline("student-1", "alice", "student", _MESSAGES)

    assert await manager_repo.get_session_insight("student-1") is None
    assert await manager_repo.get_concern_flags("student-1") == []
    assert [call["kwargs"]["label"] for call in llm.calls] == [
        "learning_evidence_extraction:student",
    ]


async def test_manager_analytics_runs_when_pipeline_enabled(
    profile_repo: ProfileRepository,
    manager_repo: ManagerAnalyticsRepository,
    conn,
) -> None:
    await _seed_course_exercise(conn, 11)
    config_repo = ConfigRepository(conn)
    await config_repo.set("manager_pipelines_enabled", "true")
    summarizer, llm = _make_summarizer(
        profile_repo,
        manager_repo,
        conn,
        [_EVIDENCE_RESPONSE, _manager_response("student-1")],
        config_repo=config_repo,
    )

    await summarizer.run_pipeline("student-1", "alice", "student", _MESSAGES)

    assert await manager_repo.get_session_insight("student-1") is not None
    assert [call["kwargs"]["label"] for call in llm.calls] == [
        "learning_evidence_extraction:student",
        "manager_analytics:student",
    ]


async def test_popup_mentor_sessions_do_not_produce_manager_analytics(
    profile_repo: ProfileRepository,
    manager_repo: ManagerAnalyticsRepository,
    conn,
) -> None:
    summarizer, llm = _make_summarizer(
        profile_repo,
        manager_repo,
        conn,
        [
            '{"exercise_outcome":{"status":"not_applicable","rationale":"No exercise."},'
            '"objective_evidence":[],"freeform_observations":[],"anchors":[],"open_threads":[]}'
        ],
    )

    await summarizer.run_pipeline("mentor-1", "alice", "mentor", _MESSAGES)

    assert await manager_repo.get_session_insight("mentor-1") is None
    assert await manager_repo.get_concern_flags("mentor-1") == []
    assert [call["kwargs"]["label"] for call in llm.calls] == [
        "learning_evidence_extraction:mentor",
    ]
