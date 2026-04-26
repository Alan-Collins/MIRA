"""Tests for supervisor session profile injection via ChatService."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from aibil.orchestration.chat_service import ChatService
from aibil.personas.prompt_loader import PromptLoader
from aibil.personas.registry import build_default_registry
from aibil.storage.base import Message, Session
from aibil.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class FakeRepo:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None):
        s = Session(conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id, user_id=user_id, created_at="t")
        self._sessions[conv_id] = s
        return s

    async def get_session(self, conv_id):
        return self._sessions.get(conv_id)

    async def list_messages(self, conv_id):
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id, role, content):
        m = Message(role=role, content=content, ts="t")
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def clear_messages(self, conv_id): pass
    async def save_code_snapshot(self, conv_id, language, content): pass
    async def get_code_snapshot(self, conv_id): return None
    async def set_session_exercise(self, conv_id, exercise_id): pass
    async def archive_session(self, conv_id, reason): pass
    async def get_active_sessions_for_exercise(self, exercise_id): return []
    async def list_conversations(self, kind, user_id): return []
    async def set_conversation_title(self, conv_id, title): pass
    async def update_conversation_title(self, conv_id, title, user_id): return False


class FakeProfileRepo:
    def __init__(self, profiles: dict[tuple[str, str], str] | None = None) -> None:
        self._profiles: dict[tuple[str, str], str] = profiles or {}

    async def get_profile(self, user_id: str, persona_name: str) -> str | None:
        return self._profiles.get((user_id, persona_name))


class FakeRunner:
    async def run(self, script, language, args=""):
        from aibil.execution.types import RunResult
        return RunResult(stdout="", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service(profile_repo=None) -> tuple[ChatService, FakeRepo, FakeWS]:
    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="LLM response")
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        profile_repo=profile_repo,
    )
    ws = FakeWS()
    return service, repo, ws


# ---------------------------------------------------------------------------
# Test 4 — Supervisor on_join injects unified profile into subsequent chat
# ---------------------------------------------------------------------------


async def test_supervisor_on_join_injects_unified_profile_into_system_prompt() -> None:
    """When a unified profile exists, on_chat_message prepends it as [CONVERSATION MEMORY]."""
    profile_text = "CONCEPT MAP\nrecursion: [MASTERED]"
    profile_repo = FakeProfileRepo({("alice", "unified"): profile_text})
    service, repo, ws = _make_service(profile_repo=profile_repo)
    service._conns.register("supervisor-abc", ws)

    await service.on_join(
        conv_id="supervisor-abc",
        is_popup=True,
        parent_conv_id="office_hours-abc",
        user_id="alice",
        ws=ws,
    )

    await service.on_chat_message(conv_id="supervisor-abc", content="hello")

    system = service._llm.complete.call_args.kwargs["system"]
    assert "[CONVERSATION MEMORY]" in system
    assert profile_text in system


# ---------------------------------------------------------------------------
# Test 5 — Supervisor on_join does not inject when no profile exists
# ---------------------------------------------------------------------------


async def test_supervisor_on_join_no_injection_when_profile_missing() -> None:
    """When no unified profile exists, the system prompt does not contain [CONVERSATION MEMORY]."""
    profile_repo = FakeProfileRepo({})
    service, repo, ws = _make_service(profile_repo=profile_repo)
    service._conns.register("supervisor-abc", ws)

    await service.on_join(
        conv_id="supervisor-abc",
        is_popup=True,
        parent_conv_id="office_hours-abc",
        user_id="alice",
        ws=ws,
    )

    await service.on_chat_message(conv_id="supervisor-abc", content="hello")

    system = service._llm.complete.call_args.kwargs["system"]
    assert "[CONVERSATION MEMORY]" not in system
