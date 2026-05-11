"""Tests for mentor_standalone summarization: template dispatch, scenario description, and content."""

from __future__ import annotations

from pathlib import Path

import aiosqlite
import pytest

from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SCHEMA_PATH
from mira.storage.base import Message
from mira.summarization.summarizer import Summarizer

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
            "('mentor-standalone-1', 'mentor_standalone', '2024-01-01T00:00:00')"
        )
        await db.execute(
            "INSERT INTO sessions (conv_id, kind, created_at) VALUES "
            "('mentor-standalone-2', 'mentor_standalone', '2024-01-01T00:00:00')"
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
    "[EXERCISE_FEEDBACK: exercise_id=42, session=alice_mentor_standalone_1]\n"
    "Student found it helpful."
)
_MERGED_SUPERVISOR = (
    "SUPERVISOR EXERCISES\n"
    "[SUPERVISOR_EXERCISE: id=42, session=alice_mentor_standalone_1]\n"
    "Status: [COMPLETED: session=alice_mentor_standalone_2]"
)
_UNIFIED = (
    "CONCEPT MAP\nrecursion: [MASTERED]\n"
    "STUDENT PREFERENCES\n[STUDENT_PREFERENCE] Prefers code examples."
)


# ---------------------------------------------------------------------------
# Template dispatch: summarize uses summarize_mentor_session.md
# ---------------------------------------------------------------------------


_SCREEN_SAFE = '{"is_safe": true}'

async def test_summarize_session_mentor_standalone_uses_summarize_mentor_template(
    make_summarizer,
) -> None:
    """mentor_standalone can still render the mentor debug-summary template directly."""
    summarizer, llm = make_summarizer([_SUPERVISOR_SUMMARY])

    await summarizer.summarize_session(
        messages=_MESSAGES,
        persona_name="mentor_standalone",
        session_id="alice_mentor_standalone_1",
        scenario_description=(
            "The HUMAN USER is a student receiving mentorship and guidance. "
            "The AI PERSONA is a genuine academic mentor — not playing a pedagogical "
            "role and not introducing deliberate errors."
        ),
        template_name="summarize_mentor_session",
    )

    # [SUPERVISOR_EXERCISE:] only appears in the mentor template, not summarize_session.md
    assert "[SUPERVISOR_EXERCISE:" in llm.calls[0]


# ---------------------------------------------------------------------------
# No [PERSONA_ERROR] in mentor summarize prompt
# ---------------------------------------------------------------------------


async def test_summarize_mentor_session_no_persona_error_in_summary_prompt(
    make_summarizer,
) -> None:
    """summarize_mentor_session.md must not contain [PERSONA_ERROR] instructions."""
    summarizer, llm = make_summarizer([_SUPERVISOR_SUMMARY])

    await summarizer.summarize_session(
        messages=_MESSAGES,
        persona_name="mentor_standalone",
        session_id="alice_mentor_standalone_1",
        template_name="summarize_mentor_session",
    )

    assert "[PERSONA_ERROR]" not in llm.calls[0]


# ---------------------------------------------------------------------------
# Scenario description marks mentor as genuine mentor
# ---------------------------------------------------------------------------


async def test_summarize_mentor_session_scenario_description_no_deliberate_errors(
    make_summarizer,
) -> None:
    """Mentor scenario description must state there are no deliberate errors."""
    summarizer, llm = make_summarizer([_SUPERVISOR_SUMMARY])

    await summarizer.summarize_session(
        messages=_MESSAGES,
        persona_name="mentor_standalone",
        session_id="alice_mentor_standalone_1",
        scenario_description=(
            "The HUMAN USER is a student receiving mentorship and guidance. "
            "The AI PERSONA is a genuine academic mentor — not playing a pedagogical "
            "role and not introducing deliberate errors."
        ),
        template_name="summarize_mentor_session",
    )

    assert "not introducing deliberate errors" in llm.calls[0].lower()


# ---------------------------------------------------------------------------
# Template dispatch: merge uses merge_mentor.md
# ---------------------------------------------------------------------------


async def test_merge_persona_profile_can_use_merge_mentor_template(
    make_summarizer, repo: ProfileRepository
) -> None:
    """The legacy mentor merge renderer remains available for derived/debug Markdown."""
    summarizer, llm = make_summarizer([_MERGED_SUPERVISOR])

    await summarizer.merge_persona_profile(
        persona_name="mentor_standalone",
        existing_profile=_SUPERVISOR_SUMMARY,
        new_session_summary=_SUPERVISOR_SUMMARY,
        earliest_session_id="alice_mentor_standalone_1",
        most_recent_session_id="alice_mentor_standalone_2",
        new_session_id="alice_mentor_standalone_2",
        template_name="merge_mentor",
    )

    assert "[FOLLOW_UP]" in llm.calls[0]


# ---------------------------------------------------------------------------
# Unified profile: mentor sections appear in system prompt
# ---------------------------------------------------------------------------


async def test_unified_profile_includes_mentor_sections(
    make_summarizer,
) -> None:
    """merge_unified_profile with a mentor_standalone profile produces mentor sections."""
    summarizer, llm = make_summarizer([_UNIFIED])

    await summarizer.merge_unified_profile(
        persona_profiles={
            "student": "CONCEPT MAP\nrecursion: [MASTERED]",
            "mentor_standalone": _SUPERVISOR_SUMMARY,
        }
    )

    assert "STUDENT PREFERENCES" in llm.calls[0]
    assert "SUPERVISOR EXERCISES" in llm.calls[0]


# ---------------------------------------------------------------------------
# Unified profile: no ERROR LOG section for mentor
# ---------------------------------------------------------------------------


async def test_unified_profile_no_error_log_for_mentor(
    make_summarizer,
) -> None:
    """merge_unified.md must explicitly state mentor_standalone has no ERROR LOG section."""
    summarizer, llm = make_summarizer([_UNIFIED])

    await summarizer.merge_unified_profile(
        persona_profiles={"mentor_standalone": _SUPERVISOR_SUMMARY}
    )

    assert "no ERROR LOG" in llm.calls[0] or "no error log" in llm.calls[0].lower()
