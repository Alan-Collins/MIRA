"""Tests for auto-greeting on new student session start."""

from __future__ import annotations

import asyncio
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

    async def append_message(self, conv_id, role, content, hidden=False):
        m = Message(role=role, content=content, ts="t", hidden=hidden)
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


class FakeRunner:
    async def run(self, script, language, args=""):
        from aibil.execution.types import RunResult
        return RunResult(stdout="", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service(llm_response: str = '{"response_message": "Hi! I need help with recursion."}') -> tuple[ChatService, FakeRepo, FakeWS, AsyncMock]:
    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value=llm_response)
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
    )
    ws = FakeWS()
    return service, repo, ws, llm


async def _flush_tasks() -> None:
    """Yield control until all pending background tasks finish."""
    for _ in range(10):
        await asyncio.sleep(0)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_auto_greeting_sent_on_new_student_session() -> None:
    """on_join() for a brand-new student session triggers auto-greeting to the LLM."""
    service, repo, ws, llm = _make_service()
    service._conns.register("office_hours-abc", ws)

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user_id="alice",
        ws=ws,
    )
    await _flush_tasks()

    msgs = await repo.list_messages("office_hours-abc")
    assert len(msgs) == 2  # hidden user greeting + visible assistant reply
    assert msgs[0].role == "user"
    assert msgs[0].content == "Hi, how can I help?"
    assert msgs[0].hidden is True
    assert msgs[1].role == "assistant"
    assert msgs[1].hidden is False
    llm.complete.assert_called_once()


async def test_auto_greeting_not_sent_on_reconnect() -> None:
    """on_join() for a session that already has messages does NOT send another greeting."""
    service, repo, ws, llm = _make_service()
    service._conns.register("office_hours-abc", ws)

    # Seed the repo with an existing message to simulate reconnect
    await repo.ensure_session("office_hours-abc", kind="student")
    await repo.append_message("office_hours-abc", "user", "Hi, how can I help?", hidden=True)
    await repo.append_message("office_hours-abc", "assistant", '{"response_message": "I need help."}')

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user_id="alice",
        ws=ws,
    )
    await _flush_tasks()

    # Still 2 messages — no new greeting appended
    msgs = await repo.list_messages("office_hours-abc")
    assert len(msgs) == 2
    llm.complete.assert_not_called()


async def test_auto_greeting_uses_topic_index_in_system_prompt() -> None:
    """Auto-greeting must use topic_index so only one topic appears in the LLM prompt."""
    from aibil.storage.exercise_repository import Exercise

    service, repo, ws, llm = _make_service()
    service._conns.register("office_hours-abc", ws)

    ex = Exercise(
        id=1, kind="ta_office_hours", title="T", description=None,
        manager_prompt=None, topics="Lists\n---\nTuples\n---\nDicts",
        is_active=True, created_at="t", updated_at="t",
    )
    service._session_exercise["office_hours-abc"] = ex
    service._session_topic_index["office_hours-abc"] = 1  # "Tuples"

    await repo.ensure_session("office_hours-abc", kind="student")
    await service._send_auto_greeting("office_hours-abc")

    system_prompt = llm.complete.call_args.kwargs["system"]
    assert "Tuples" in system_prompt
    assert "Lists" not in system_prompt
    assert "Dicts" not in system_prompt


async def test_history_snapshot_excludes_hidden_messages() -> None:
    """HistorySnapshot sent to client omits hidden messages."""
    service, repo, ws, llm = _make_service()
    service._conns.register("office_hours-abc", ws)

    # Seed session with a hidden greeting + visible assistant reply
    await repo.ensure_session("office_hours-abc", kind="student")
    await repo.append_message("office_hours-abc", "user", "Hi, how can I help?", hidden=True)
    await repo.append_message("office_hours-abc", "assistant", '{"response_message": "I need help with recursion."}')

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user_id="alice",
        ws=ws,
    )

    snapshot = next(m for m in ws.sent if m.get("type") == "history_snapshot")
    assert len(snapshot["messages"]) == 1  # only the visible assistant message
    assert snapshot["messages"][0]["role"] == "assistant"
