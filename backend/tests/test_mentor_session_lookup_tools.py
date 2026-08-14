"""Mentor session-lookup tools: list_mentor_sessions, get_session_summary,
get_session_transcript. Ownership enforcement is mandatory — a conv_id the
student does not own must never return content.
"""

from __future__ import annotations

import json
from pathlib import Path

from mira.orchestration.tools.mentor import (
    MENTOR_STANDALONE_TOOLS,
    MentorStandaloneToolExecutor,
)
from mira.personas.prompt_loader import PromptLoader
from mira.storage.base import ConversationMeta, Message, Session

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


class FakeConvRepo:
    def __init__(self) -> None:
        # conv_id -> owner user_id (str)
        self.owners: dict[str, str] = {}
        self.messages: dict[str, list[Message]] = {}
        self.sessions: dict[str, Session] = {}
        self.conversations: list[ConversationMeta] = []

    async def get_session_owner(self, conv_id: str) -> str | None:
        return self.owners.get(conv_id)

    async def get_session(self, conv_id: str) -> Session | None:
        return self.sessions.get(conv_id)

    async def list_messages(self, conv_id: str) -> list[Message]:
        return self.messages.get(conv_id, [])

    async def list_conversations(self, kind: str, user_id: str) -> list[ConversationMeta]:
        assert kind == "mentor_standalone"
        return self.conversations


class FakeProfileRepo:
    def __init__(self, summaries: dict[str, str] | None = None) -> None:
        self.summaries = summaries or {}

    async def get_latest_session_summary(self, conv_id: str) -> str | None:
        return self.summaries.get(conv_id)


def _executor(conv_repo, profile_repo=None, user_id=7) -> MentorStandaloneToolExecutor:
    async def _broadcast(conv_id, msg):
        pass

    return MentorStandaloneToolExecutor(
        conv_id="mentor-standalone-current",
        user_id=user_id,
        owner_uid=user_id,
        exercise_repo=None,
        profile_repo=profile_repo,
        conv_repo=conv_repo,
        user_repo=None,
        evidence_repo=None,
        course_repo=None,
        learning_state_service=None,
        llm=None,
        prompts=PromptLoader(PROMPTS_DIR),
        broadcast=_broadcast,
        set_preferred_name=lambda name: None,
        runner=None,
    )


def test_lookup_tools_are_registered() -> None:
    names = {t["name"] for t in MENTOR_STANDALONE_TOOLS}
    assert {"list_mentor_sessions", "get_session_summary", "get_session_transcript"} <= names


async def test_list_mentor_sessions_returns_conversations() -> None:
    conv_repo = FakeConvRepo()
    conv_repo.conversations = [
        ConversationMeta(
            conv_id="mentor-standalone-a",
            title="Recursion chat",
            created_at="2026-07-01T00:00:00",
            last_message_at="2026-07-02T00:00:00",
        )
    ]
    result = await _executor(conv_repo).execute("list_mentor_sessions", {})
    assert "mentor-standalone-a" in result
    assert "Recursion chat" in result


async def test_list_mentor_sessions_empty() -> None:
    result = await _executor(FakeConvRepo()).execute("list_mentor_sessions", {})
    assert "No past mentor conversations" in result


async def test_get_session_summary_owned_returns_summary() -> None:
    conv_repo = FakeConvRepo()
    conv_repo.owners["office_hours-1"] = "7"
    profile = FakeProfileRepo({"office_hours-1": "They understood base cases."})
    result = await _executor(conv_repo, profile).execute(
        "get_session_summary", {"conv_id": "office_hours-1"}
    )
    assert result == "They understood base cases."


async def test_get_session_summary_not_owned_is_refused() -> None:
    conv_repo = FakeConvRepo()
    conv_repo.owners["office_hours-1"] = "999"  # someone else's session
    profile = FakeProfileRepo({"office_hours-1": "secret"})
    result = await _executor(conv_repo, profile, user_id=7).execute(
        "get_session_summary", {"conv_id": "office_hours-1"}
    )
    assert "secret" not in result
    assert result.startswith("Error:")


async def test_get_session_summary_missing_session_is_refused() -> None:
    conv_repo = FakeConvRepo()  # no owner recorded → session unknown
    result = await _executor(conv_repo, FakeProfileRepo()).execute(
        "get_session_summary", {"conv_id": "nope-1"}
    )
    assert result.startswith("Error:")


async def test_get_session_summary_owned_no_summary_falls_back() -> None:
    conv_repo = FakeConvRepo()
    conv_repo.owners["mentor-standalone-b"] = "7"
    result = await _executor(conv_repo, FakeProfileRepo()).execute(
        "get_session_summary", {"conv_id": "mentor-standalone-b"}
    )
    assert "get_session_transcript" in result


async def test_get_session_transcript_owned_returns_visible_only() -> None:
    conv_repo = FakeConvRepo()
    conv_repo.owners["mentor-standalone-b"] = "7"
    conv_repo.sessions["mentor-standalone-b"] = Session(
        conv_id="mentor-standalone-b", kind="mentor_standalone", user_id="7"
    )
    conv_repo.messages["mentor-standalone-b"] = [
        Message(role="user", content="hello", ts="t1"),
        Message(role="assistant", content="hi there", ts="t2"),
        Message(role="user", content="HIDDEN PLUMBING", ts="t3", hidden=True),
        Message(role="user", content="tool row", ts="t4", content_json="[]"),
    ]
    result = await _executor(conv_repo).execute(
        "get_session_transcript", {"conv_id": "mentor-standalone-b"}
    )
    assert "hello" in result
    assert "hi there" in result
    assert "Mentor" in result
    assert "HIDDEN PLUMBING" not in result
    assert "tool row" not in result


async def test_get_session_transcript_drops_the_ai_dev_tool_source() -> None:
    """The aidev persona's ``code`` body never reaches the mentor.

    Not secrecy — a debrief may discuss anything the exercise concealed — but
    cost: the tool's full source is by far the largest block in the transcript
    and buys nothing here. What it *said* stays, and so does its
    ``decision_log``, which is the small, load-bearing part.
    """
    conv_repo = FakeConvRepo()
    conv_repo.owners["aidev-1"] = "7"
    conv_repo.sessions["aidev-1"] = Session(
        conv_id="aidev-1", kind="ai_assisted_dev", user_id="7"
    )
    conv_repo.messages["aidev-1"] = [
        Message(role="user", content="Build me a line counter.", ts="t1"),
        Message(
            role="assistant",
            content=json.dumps({
                "response_message": "Built it — try `count.py`.",
                "code": {
                    "language": "python",
                    "content": "SENTINEL_TOOL_SOURCE = 1",
                },
                "decision_log": [
                    {
                        "point_uid": "blank-lines",
                        "reading": "blank lines counted",
                        "pinned_by_student": False,
                    }
                ],
            }),
            ts="t2",
        ),
    ]
    result = await _executor(conv_repo).execute(
        "get_session_transcript", {"conv_id": "aidev-1"}
    )
    assert "SENTINEL_TOOL_SOURCE" not in result
    assert "Built it" in result
    assert "blank-lines" in result


async def test_get_session_transcript_keeps_persona_json_for_other_kinds() -> None:
    """Only the aidev source is dropped. A pair session's private fields stay:
    concealment there protects in-exercise roleplay, not the debrief."""
    conv_repo = FakeConvRepo()
    conv_repo.owners["pair-1"] = "7"
    conv_repo.sessions["pair-1"] = Session(
        conv_id="pair-1", kind="pair_coder", user_id="7"
    )
    conv_repo.messages["pair-1"] = [
        Message(
            role="assistant",
            content=json.dumps({
                "response_message": "What should the loop do?",
                "planned_code": "for i in range(n):",
                "scratchpad": "leave the off-by-one in place",
            }),
            ts="t1",
        ),
    ]
    result = await _executor(conv_repo).execute(
        "get_session_transcript", {"conv_id": "pair-1"}
    )
    assert "planned_code" in result
    assert "off-by-one" in result


async def test_get_session_transcript_not_owned_is_refused() -> None:
    conv_repo = FakeConvRepo()
    conv_repo.owners["mentor-standalone-b"] = "42"
    conv_repo.messages["mentor-standalone-b"] = [
        Message(role="user", content="private", ts="t1"),
    ]
    result = await _executor(conv_repo, user_id=7).execute(
        "get_session_transcript", {"conv_id": "mentor-standalone-b"}
    )
    assert "private" not in result
    assert result.startswith("Error:")
