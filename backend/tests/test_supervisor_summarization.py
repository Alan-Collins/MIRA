"""Tests for supervisor_standalone summarization: template dispatch, scenario description, and content."""

from __future__ import annotations

from pathlib import Path

import aiosqlite
import pytest

from aibil.storage.profile_repository import ProfileRepository
from aibil.storage.sqlite import SCHEMA_PATH
from aibil.storage.base import Message
from aibil.summarization.summarizer import Summarizer

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "test.sqlite") as db:
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        await db.executescript(schema)
        await db.execute(
            "INSERT INTO sessions (conv_id, kind, created_at) VALUES "
            "('supervisor-standalone-1', 'supervisor_standalone', '2024-01-01T00:00:00')"
        )
        await db.execute(
            "INSERT INTO sessions (conv_id, kind, created_at) VALUES "
            "('supervisor-standalone-2', 'supervisor_standalone', '2024-01-01T00:00:00')"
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
        self.calls: list[str] = []

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        self.calls.append(system)
        response = self._responses[self._index]
        self._index += 1
        return response


@pytest.fixture
def make_summarizer(repo: ProfileRepository):
    def _factory(responses: list[str]) -> tuple[Summarizer, MockLLM]:
        llm = MockLLM(responses)
        s = Summarizer(llm=llm, profile_repo=repo, prompts_dir=PROMPTS_DIR)
        return s, llm
    return _factory


_MESSAGES = [
    Message(role="user", content="What should I focus on next?", ts="t1"),
    Message(role="assistant", content="Let's look at your profile.", ts="t2"),
    Message(role="user", content="I completed the recursion exercise.", ts="t3"),
]

_SUPERVISOR_SUMMARY = (
    "SUPERVISOR EXERCISES\nNone this session.\n"
    "EXERCISE FEEDBACK\n"
    "[EXERCISE_FEEDBACK: exercise_id=42, session=alice_supervisor_standalone_1]\n"
    "Student found it helpful."
)
_MERGED_SUPERVISOR = (
    "SUPERVISOR EXERCISES\n"
    "[SUPERVISOR_EXERCISE: id=42, session=alice_supervisor_standalone_1]\n"
    "Status: [COMPLETED: session=alice_supervisor_standalone_2]"
)
_UNIFIED = (
    "CONCEPT MAP\nrecursion: [MASTERED]\n"
    "STUDENT PREFERENCES\n[STUDENT_PREFERENCE] Prefers code examples."
)


# ---------------------------------------------------------------------------
# Template dispatch: summarize uses summarize_supervisor_session.md
# ---------------------------------------------------------------------------


async def test_run_pipeline_supervisor_standalone_uses_summarize_supervisor_template(
    make_summarizer,
) -> None:
    """run_pipeline for supervisor_standalone loads summarize_supervisor_session.md."""
    summarizer, llm = make_summarizer([_SUPERVISOR_SUMMARY, _UNIFIED])

    await summarizer.run_pipeline(
        "supervisor-standalone-1", "alice", "supervisor_standalone", _MESSAGES
    )

    # [SUPERVISOR_EXERCISE:] only appears in the supervisor template, not summarize_session.md
    assert "[SUPERVISOR_EXERCISE:" in llm.calls[0]


# ---------------------------------------------------------------------------
# No [PERSONA_ERROR] in supervisor summarize prompt
# ---------------------------------------------------------------------------


async def test_run_pipeline_supervisor_standalone_no_persona_error_in_summary_prompt(
    make_summarizer,
) -> None:
    """summarize_supervisor_session.md must not contain [PERSONA_ERROR] instructions."""
    summarizer, llm = make_summarizer([_SUPERVISOR_SUMMARY, _UNIFIED])

    await summarizer.run_pipeline(
        "supervisor-standalone-1", "alice", "supervisor_standalone", _MESSAGES
    )

    assert "[PERSONA_ERROR]" not in llm.calls[0]


# ---------------------------------------------------------------------------
# Scenario description marks supervisor as genuine mentor
# ---------------------------------------------------------------------------


async def test_run_pipeline_supervisor_standalone_scenario_description_no_deliberate_errors(
    make_summarizer,
) -> None:
    """Supervisor scenario description must state there are no deliberate errors."""
    summarizer, llm = make_summarizer([_SUPERVISOR_SUMMARY, _UNIFIED])

    await summarizer.run_pipeline(
        "supervisor-standalone-1", "alice", "supervisor_standalone", _MESSAGES
    )

    assert "not introducing deliberate errors" in llm.calls[0].lower()


# ---------------------------------------------------------------------------
# Template dispatch: merge uses merge_supervisor.md
# ---------------------------------------------------------------------------


async def test_run_pipeline_supervisor_standalone_uses_merge_supervisor_template(
    make_summarizer, repo: ProfileRepository
) -> None:
    """Second supervisor_standalone session uses merge_supervisor template (not merge_persona)."""
    await repo.upsert_profile("alice", "supervisor_standalone", _SUPERVISOR_SUMMARY)
    await repo.save_session_summary(
        conv_id="supervisor-standalone-1",
        user_id="alice",
        persona_name="supervisor_standalone",
        session_id="alice_supervisor_standalone_1",
        summary_text=_SUPERVISOR_SUMMARY,
    )

    summarizer, llm = make_summarizer([_SUPERVISOR_SUMMARY, _MERGED_SUPERVISOR, _UNIFIED])

    await summarizer.run_pipeline(
        "supervisor-standalone-2", "alice", "supervisor_standalone", _MESSAGES
    )

    # Second LLM call is the merge — must come from merge_supervisor.md
    assert "[FOLLOW_UP]" in llm.calls[1]


# ---------------------------------------------------------------------------
# Unified profile: supervisor sections appear in system prompt
# ---------------------------------------------------------------------------


async def test_unified_profile_includes_supervisor_sections(
    make_summarizer,
) -> None:
    """merge_unified_profile with a supervisor_standalone profile produces supervisor sections."""
    summarizer, llm = make_summarizer([_UNIFIED])

    await summarizer.merge_unified_profile(
        persona_profiles={
            "student": "CONCEPT MAP\nrecursion: [MASTERED]",
            "supervisor_standalone": _SUPERVISOR_SUMMARY,
        }
    )

    assert "STUDENT PREFERENCES" in llm.calls[0]
    assert "SUPERVISOR EXERCISES" in llm.calls[0]


# ---------------------------------------------------------------------------
# Unified profile: no ERROR LOG section for supervisor
# ---------------------------------------------------------------------------


async def test_unified_profile_no_error_log_for_supervisor(
    make_summarizer,
) -> None:
    """merge_unified.md must explicitly state supervisor_standalone has no ERROR LOG section."""
    summarizer, llm = make_summarizer([_UNIFIED])

    await summarizer.merge_unified_profile(
        persona_profiles={"supervisor_standalone": _SUPERVISOR_SUMMARY}
    )

    assert "no ERROR LOG" in llm.calls[0] or "no error log" in llm.calls[0].lower()
