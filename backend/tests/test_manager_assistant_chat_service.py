"""Tests for manager_assistant routing and tool-backed chat flow."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from unittest.mock import AsyncMock

from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry, kind_for_conv_id
from mira.storage.base import Message, Session
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


class FakeRepo:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None):
        session = Session(
            conv_id=conv_id,
            kind=kind,
            parent_conv_id=parent_conv_id,
            user_id=user_id,
            created_at="t",
        )
        self._sessions[conv_id] = session
        return session

    async def get_session(self, conv_id):
        return self._sessions.get(conv_id)

    async def get_session_owner(self, conv_id):
        session = self._sessions.get(conv_id)
        return session.user_id if session else None

    async def list_messages(self, conv_id):
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id, role, content, hidden=False):
        message = Message(role=role, content=content, ts="t", hidden=hidden)
        self._messages.setdefault(conv_id, []).append(message)
        return message

    async def clear_messages(self, conv_id): pass
    async def save_code_snapshot(self, conv_id, language, content): pass
    async def get_code_snapshot(self, conv_id): return None
    async def set_session_exercise(self, conv_id, exercise_id): pass
    async def archive_session(self, conv_id, reason): pass
    async def get_active_sessions_for_exercise(self, exercise_id): return []
    async def list_conversations(self, kind, user_id): return []
    async def set_conversation_title(self, conv_id, title): pass
    async def update_conversation_title(self, conv_id, title, user_id): return False
    async def has_any_mentor_messages(self, user_id): return False


class FakeRunner:
    async def run(self, script, language, args=""):
        from mira.execution.types import RunResult

        return RunResult(stdout="", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


class FakeUserRepo:
    async def list_users(self) -> list[Any]:
        from mira.auth.models import User

        return [
            User(id=7, username="alice", role="user", preferred_name="Alice"),
            User(id=8, username="bob", role="user", preferred_name="Bobby"),
        ]


class FakeManagerAnalyticsService:
    async def get_overview(self) -> dict[str, Any]:
        return {
            "totals": {
                "session_count": 4,
                "student_count": 2,
                "exercise_count": 1,
                "concern_count": 1,
            },
            "most_missed_topics": [
                {
                    "topic": "loops",
                    "session_count": 2,
                    "user_count": 1,
                    "evidence_link": "mira://evidence?conv_id=student-1&user_id=7&tab=summary",
                }
            ],
            "high_repeat_mentor_users": [],
            "high_abandonment_exercises": [],
            "completed_followed_by_persistent_confusion": [],
            "objectives": {
                "mastery_distribution": [
                    {
                        "objective_id": 21,
                        "objective_slug": "tuple-mutability",
                        "objective_label": "Tuple mutability",
                        "student_count": 2,
                        "mastered_count": 1,
                        "misconception_count": 1,
                        "evidence_link": "mira://evidence?conv_id=pair-1&user_id=7&tab=transcript",
                    }
                ],
                "misconception_frequency": [
                    {
                        "objective_slug": "tuple-mutability",
                        "event_count": 1,
                        "student_count": 1,
                        "evidence_link": "mira://evidence?conv_id=pair-1&user_id=7&tab=transcript",
                    }
                ],
                "exercise_completion_vs_mastery": [
                    {
                        "exercise_id": 11,
                        "exercise_title": "Loops Drill",
                        "completed_count": 1,
                        "mastered_student_count": 0,
                        "completed_without_mastery_count": 1,
                        "evidence_link": "mira://evidence?conv_id=student-1&user_id=7&tab=summary",
                    }
                ],
                "regression_cases": [],
                "assignment_gaps": [],
                "students_needing_follow_up": [],
            },
        }

    async def get_student_detail(self, user_id: str) -> dict[str, Any]:
        return {
            "user_id": user_id,
            "username": "alice",
            "preferred_name": "Alice",
            "profile_text": "Unified profile text.",
            "mentor_session_count": 2,
            "high_repeat_mentor": True,
            "most_missed_topics": [{"topic": "loops", "session_count": 2, "user_count": 1}],
            "exercises": [
                {
                    "exercise_id": 11,
                    "title": "Loops Drill",
                    "latest_status": "completed",
                    "latest_effectiveness": "mixed",
                    "difficulty_topics": ["loops"],
                    "persistent_confusion": True,
                    "evidence_link": f"mira://evidence?conv_id=student-1&user_id={user_id}&tab=summary",
                }
            ],
            "completed_followed_by_persistent_confusion": [
                {
                    "user_id": user_id,
                    "exercise_id": 11,
                    "topics": ["loops"],
                    "summary_link": f"mira://evidence?conv_id=student-1&user_id={user_id}&tab=summary",
                    "profile_link": f"mira://evidence?conv_id=student-1&user_id={user_id}&tab=profile",
                }
            ],
            "objective_states": [
                {
                    "objective_id": 21,
                    "objective_slug": "tuple-mutability",
                    "objective_label": "Tuple mutability",
                    "current_status": "misconception",
                    "trend": "regression",
                    "evidence_link": f"mira://evidence?conv_id=pair-1&user_id={user_id}&tab=transcript",
                }
            ],
        }

    async def get_exercise_detail(self, exercise_id: int) -> dict[str, Any]:
        return {
            "exercise_id": exercise_id,
            "title": "Loops Drill",
            "description": "Practice loops.",
            "outcome_counts": {"completed": 1, "abandoned": 0, "insufficient_evidence": 0},
            "most_missed_topics": [{"topic": "loops", "session_count": 1, "user_count": 1}],
            "students": [
                {
                    "user_id": "7",
                    "username": "alice",
                    "preferred_name": "Alice",
                    "latest_status": "completed",
                    "latest_effectiveness": "mixed",
                    "difficulty_topics": ["loops"],
                    "persistent_confusion": True,
                    "evidence_link": "mira://evidence?conv_id=student-1&user_id=7&tab=summary",
                }
            ],
        }

    async def get_concerns(self) -> dict[str, Any]:
        return {
            "items": [
                {
                    "id": 1,
                    "user_id": "7",
                    "username": "alice",
                    "preferred_name": "Alice",
                    "conv_id": "student-1",
                    "exercise_id": 11,
                    "exercise_title": "Loops Drill",
                    "category": "stress",
                    "severity": "medium",
                    "description": "The student sounded uncertain.",
                    "evidence_excerpt": "I still do not trust my answer.",
                    "summary_text": "The student finished but remained uncertain.",
                    "evidence_link": "mira://evidence?conv_id=student-1&user_id=7&tab=transcript",
                }
            ]
        }

    async def get_evidence(self, conv_id: str) -> dict[str, Any]:
        return {
            "conv_id": conv_id,
            "user_id": "7",
            "exercise_id": 11,
            "session_kind": "student",
            "transcript_messages": [
                {"role": "user", "content": "I still do not trust my answer.", "ts": "t"}
            ],
            "summary_text": "The student finished but remained uncertain.",
            "profile_text": "Unified profile text.",
            "links": {
                "transcript": f"mira://evidence?conv_id={conv_id}&user_id=7&tab=transcript",
                "summary": f"mira://evidence?conv_id={conv_id}&user_id=7&tab=summary",
                "profile": f"mira://evidence?conv_id={conv_id}&user_id=7&tab=profile",
            },
        }


class FakeLLMManagerTools:
    def __init__(self, tool_name: str, tool_input: dict[str, Any]) -> None:
        self.tool_name = tool_name
        self.tool_input = tool_input
        self.tool_result: str | None = None
        self.kwargs: dict[str, Any] | None = None
        self.complete = AsyncMock(return_value="unused")

    async def complete_with_tools(
        self,
        *,
        system,
        messages,
        tools,
        tool_executor,
        model=None,
        max_tokens=None,
        cache=False,
        **kwargs,
    ) -> str:
        self.kwargs = {
            "system": system,
            "messages": messages,
            "tools": tools,
            "model": model,
            "cache": cache,
            **kwargs,
        }
        self.tool_result = await tool_executor(self.tool_name, self.tool_input)
        return f"Tool reply:\n\n{self.tool_result}"


def _make_service(llm: FakeLLMManagerTools) -> tuple[ChatService, FakeRepo, FakeWS]:
    repo = FakeRepo()
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        user_repo=FakeUserRepo(),
        manager_analytics_service=FakeManagerAnalyticsService(),
    )
    ws = FakeWS()
    return service, repo, ws


async def test_manager_assistant_conv_id_resolves_to_new_persona_kind() -> None:
    assert kind_for_conv_id("manager-assistant-xyz") == "manager_assistant"


async def test_manager_assistant_uses_complete_with_tools_for_student_overview() -> None:
    llm = FakeLLMManagerTools("get_student_overview", {"user_id": "7"})
    service, repo, ws = _make_service(llm)
    service._conns.register("manager-assistant-1", ws)

    await service.on_join(
        conv_id="manager-assistant-1",
        is_popup=False,
        parent_conv_id=None,
        user_id="admin",
        numeric_user_id=1,
        ws=ws,
    )
    await service.on_chat_message(
        conv_id="manager-assistant-1",
        content="Give me a quick summary of student 7.",
        user_id="admin",
        numeric_user_id=1,
    )

    assert llm.kwargs is not None
    assert llm.kwargs["cache"] is True
    assert llm.kwargs["label"] == "manager_assistant"
    tool_names = {tool["name"] for tool in llm.kwargs["tools"]}
    assert tool_names == {
        "get_cohort_overview",
        "search_students",
        "lookup_student",
        "get_student_overview",
        "get_exercise_overview",
        "get_flagged_concerns",
        "get_topic_overview",
        "get_exercise_effectiveness",
        "get_conversation_evidence",
        "get_unified_profile",
    }

    assert llm.tool_result is not None
    assert "Objective states:" in llm.tool_result
    assert "tuple-mutability" in llm.tool_result
    assert "mira://evidence?conv_id=student-1&user_id=7&tab=summary" in llm.tool_result
    assert "mira://evidence?conv_id=student-1&user_id=7&tab=profile" in llm.tool_result

    messages = await repo.list_messages("manager-assistant-1")
    assert messages[-1].role == "assistant"
    assert "Tool reply:" in messages[-1].content


async def test_manager_assistant_conversation_evidence_tool_returns_all_tabs() -> None:
    llm = FakeLLMManagerTools("get_conversation_evidence", {"conv_id": "student-1"})
    service, _, ws = _make_service(llm)
    service._conns.register("manager-assistant-2", ws)

    await service.on_join(
        conv_id="manager-assistant-2",
        is_popup=False,
        parent_conv_id=None,
        user_id="admin",
        numeric_user_id=1,
        ws=ws,
    )
    await service.on_chat_message(
        conv_id="manager-assistant-2",
        content="Show me the evidence for student-1.",
        user_id="admin",
        numeric_user_id=1,
    )

    assert llm.tool_result is not None
    assert "[Transcript](mira://evidence?conv_id=student-1&user_id=7&tab=transcript)" in llm.tool_result
    assert "[Session summary](mira://evidence?conv_id=student-1&user_id=7&tab=summary)" in llm.tool_result
    assert "[Unified profile](mira://evidence?conv_id=student-1&user_id=7&tab=profile)" in llm.tool_result


async def test_manager_assistant_student_lookup_matches_username_and_preferred_name() -> None:
    llm = FakeLLMManagerTools("lookup_student", {"query": "ali"})
    service, _, ws = _make_service(llm)
    service._conns.register("manager-assistant-3", ws)

    await service.on_join(
        conv_id="manager-assistant-3",
        is_popup=False,
        parent_conv_id=None,
        user_id="admin",
        numeric_user_id=1,
        ws=ws,
    )
    await service.on_chat_message(
        conv_id="manager-assistant-3",
        content="Find Ali for me.",
        user_id="admin",
        numeric_user_id=1,
    )

    assert llm.tool_result is not None
    assert "alice" in llm.tool_result
    assert "Alice" in llm.tool_result
