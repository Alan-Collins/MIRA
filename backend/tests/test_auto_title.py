"""Auto-title generation for mentor_standalone sessions.

Covers:
- After the first assistant reply, a background task calls the LLM and stores
  the result as conversation_title.
- On subsequent exchanges the title is NOT regenerated.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import Message, Session


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------

class FakeRepo:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}
        self._titles: dict[str, str] = {}

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None):
        if conv_id not in self._sessions:
            self._sessions[conv_id] = Session(
                conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id, user_id=user_id
            )
        return self._sessions[conv_id]

    async def get_session(self, conv_id):
        return self._sessions.get(conv_id)

    async def get_session_owner(self, conv_id):
        return None

    async def list_messages(self, conv_id):
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id, role, content):
        ts = "2024-01-01T00:00:00"
        msg = Message(role=role, content=content, ts=ts)
        self._messages.setdefault(conv_id, []).append(msg)
        return msg

    async def clear_messages(self, conv_id):
        self._messages.pop(conv_id, None)

    async def save_code_snapshot(self, conv_id, language, content):
        pass

    async def get_code_snapshot(self, conv_id):
        return None

    async def set_session_exercise(self, conv_id, exercise_id):
        pass

    async def archive_session(self, conv_id, reason):
        pass

    async def get_active_sessions_for_exercise(self, exercise_id):
        return []

    async def set_conversation_title(self, conv_id, title):
        self._titles[conv_id] = title

    async def list_conversations(self, kind, user_id):
        return []

    async def update_conversation_title(self, conv_id, title, user_id):
        session = self._sessions.get(conv_id)
        if session is None:
            return False
        if session.user_id != user_id:
            return False
        self._titles[conv_id] = title
        return True


class FakeRunner:
    async def run(self, code, language, args=""):
        from mira.execution.types import RunResult
        return RunResult(stdout="", stderr="", exit_code=0)


class FakeConnManager:
    def __init__(self):
        self.sent = []

    async def broadcast(self, conv_id, payload):
        self.sent.append((conv_id, payload))


PROMPTS_DIR = __import__("pathlib").Path(__file__).resolve().parents[2] / "docs" / "prompts"


def _make_service(repo, llm_mock, conn_manager=None):
    if conn_manager is None:
        conn_manager = FakeConnManager()
    return ChatService(
        repo=repo,
        llm=llm_mock,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_auto_title_generated_after_first_exchange():
    """After the first user→assistant exchange, set_conversation_title is called."""
    repo = FakeRepo()
    conv_id = "mentor-standalone-t1"
    await repo.ensure_session(conv_id, kind="mentor_standalone", parent_conv_id=None)

    llm = AsyncMock()
    llm.complete_with_tools = AsyncMock(return_value="Hello, how can I help?")
    llm.complete.side_effect = ["Learning Python"]
    service = _make_service(repo, llm)

    await service.on_chat_message(conv_id=conv_id, content="Hi there")

    # Let the background task run
    await asyncio.sleep(0.05)

    assert repo._titles.get(conv_id) == "Learning Python"
    # complete_with_tools once for chat reply, complete once for auto-title
    assert llm.complete_with_tools.call_count == 1
    assert llm.complete.call_count == 1


@pytest.mark.asyncio
async def test_auto_title_not_regenerated_on_second_exchange():
    """On the second exchange, the title is not overwritten."""
    repo = FakeRepo()
    conv_id = "mentor-standalone-t2"
    await repo.ensure_session(conv_id, kind="mentor_standalone", parent_conv_id=None)

    llm = AsyncMock()
    # Two chat replies via complete_with_tools; one auto-title via complete
    llm.complete_with_tools = AsyncMock(side_effect=["First reply", "Second reply"])
    llm.complete.side_effect = ["Auto title"]
    service = _make_service(repo, llm)

    # First exchange
    await service.on_chat_message(conv_id=conv_id, content="First message")
    await asyncio.sleep(0.05)

    # Second exchange
    await service.on_chat_message(conv_id=conv_id, content="Second message")
    await asyncio.sleep(0.05)

    # Title still from the first auto-title call
    assert repo._titles.get(conv_id) == "Auto title"
    assert llm.complete_with_tools.call_count == 2
    assert llm.complete.call_count == 1


@pytest.mark.asyncio
async def test_auto_title_propagates_numeric_user_id_to_llm():
    """When the chat caller provides numeric_user_id, the auto-title LLM call carries user_id."""
    repo = FakeRepo()
    conv_id = "mentor-standalone-uid"
    await repo.ensure_session(conv_id, kind="mentor_standalone", parent_conv_id=None, user_id=77)

    llm = AsyncMock()
    llm.complete_with_tools = AsyncMock(return_value="Hello there.")
    llm.complete.side_effect = ["Topic title"]
    service = _make_service(repo, llm)

    await service.on_chat_message(
        conv_id=conv_id, content="Hi", user=UserRef(id=77, username="alice")
    )
    await asyncio.sleep(0.05)

    # The single `complete` call is the auto-title call.
    assert llm.complete.call_count == 1
    auto_title_kwargs = llm.complete.call_args.kwargs
    assert auto_title_kwargs.get("user_id") == 77


@pytest.mark.asyncio
async def test_auto_title_does_not_store_empty_string():
    """When the LLM returns an empty string, set_conversation_title is NOT called."""
    repo = FakeRepo()
    conv_id = "mentor-standalone-empty"
    await repo.ensure_session(conv_id, kind="mentor_standalone", parent_conv_id=None)

    llm = AsyncMock()
    llm.complete_with_tools = AsyncMock(return_value="Hello!")
    llm.complete.side_effect = [""]
    service = _make_service(repo, llm)

    await service.on_chat_message(conv_id=conv_id, content="Hi")
    await asyncio.sleep(0.05)

    assert conv_id not in repo._titles


@pytest.mark.asyncio
async def test_auto_title_does_not_store_whitespace_only():
    """When the LLM returns only whitespace, set_conversation_title is NOT called."""
    repo = FakeRepo()
    conv_id = "mentor-standalone-ws"
    await repo.ensure_session(conv_id, kind="mentor_standalone", parent_conv_id=None)

    llm = AsyncMock()
    llm.complete_with_tools = AsyncMock(return_value="Hello!")
    llm.complete.side_effect = ["   \n  "]
    service = _make_service(repo, llm)

    await service.on_chat_message(conv_id=conv_id, content="Hi")
    await asyncio.sleep(0.05)

    assert conv_id not in repo._titles


@pytest.mark.asyncio
async def test_auto_title_messages_end_with_user_role():
    """The LLM call for auto-title must have messages ending in 'user' so the model
    generates a fresh response rather than continuing the assistant's previous reply."""
    repo = FakeRepo()
    conv_id = "mentor-standalone-t4"
    await repo.ensure_session(conv_id, kind="mentor_standalone", parent_conv_id=None)

    captured_title_calls: list[dict] = []

    async def fake_complete(**kwargs):
        captured_title_calls.append(kwargs)
        return "Some title"

    llm = AsyncMock()
    llm.complete_with_tools = AsyncMock(return_value="Chat reply")
    llm.complete.side_effect = fake_complete
    service = _make_service(repo, llm)

    await service.on_chat_message(conv_id=conv_id, content="Hi there")
    await asyncio.sleep(0.05)

    assert len(captured_title_calls) == 1
    title_call_messages = captured_title_calls[0].get("messages", [])
    assert title_call_messages, "auto-title call must include messages"
    assert title_call_messages[-1]["role"] == "user", (
        "last message in auto-title call must be 'user' role so the model generates "
        "a fresh response, not a continuation of the assistant's prior reply"
    )


@pytest.mark.asyncio
async def test_auto_title_broadcasts_to_clients():
    """After a title is stored, a conversation_title message is broadcast so the
    client sidebar updates without a refetch."""
    repo = FakeRepo()
    conn = FakeConnManager()
    conv_id = "mentor-standalone-broadcast"
    await repo.ensure_session(conv_id, kind="mentor_standalone", parent_conv_id=None)

    llm = AsyncMock()
    llm.complete_with_tools = AsyncMock(return_value="Hello!")
    llm.complete.side_effect = ["Recursion Basics"]
    service = _make_service(repo, llm, conn_manager=conn)

    await service.on_chat_message(conv_id=conv_id, content="Hi")
    await asyncio.sleep(0.05)

    title_msgs = [
        payload for (cid, payload) in conn.sent
        if isinstance(payload, dict)
        and payload.get("type") == "conversation_title"
        and cid == conv_id
    ]
    assert len(title_msgs) == 1
    assert title_msgs[0]["title"] == "Recursion Basics"
    assert title_msgs[0]["conv_id"] == conv_id


@pytest.mark.asyncio
async def test_auto_title_does_not_broadcast_on_empty_title():
    """When the LLM returns an empty title, no conversation_title message is sent."""
    repo = FakeRepo()
    conn = FakeConnManager()
    conv_id = "mentor-standalone-no-broadcast"
    await repo.ensure_session(conv_id, kind="mentor_standalone", parent_conv_id=None)

    llm = AsyncMock()
    llm.complete_with_tools = AsyncMock(return_value="Hello!")
    llm.complete.side_effect = ["   "]
    service = _make_service(repo, llm, conn_manager=conn)

    await service.on_chat_message(conv_id=conv_id, content="Hi")
    await asyncio.sleep(0.05)

    title_msgs = [
        payload for (_cid, payload) in conn.sent
        if isinstance(payload, dict) and payload.get("type") == "conversation_title"
    ]
    assert title_msgs == []


@pytest.mark.asyncio
async def test_auto_title_uses_short_summarize_prompt():
    """The auto-title LLM call uses a short summarize prompt, not the full persona prompt."""
    repo = FakeRepo()
    conv_id = "mentor-standalone-t3"
    await repo.ensure_session(conv_id, kind="mentor_standalone", parent_conv_id=None)

    captured_title_calls: list[dict] = []

    async def fake_complete(**kwargs):
        captured_title_calls.append(kwargs)
        return "Some title"

    llm = AsyncMock()
    llm.complete_with_tools = AsyncMock(return_value="Chat reply")
    llm.complete.side_effect = fake_complete
    service = _make_service(repo, llm)

    await service.on_chat_message(conv_id=conv_id, content="Hi")
    await asyncio.sleep(0.05)

    assert len(captured_title_calls) == 1
    title_call = captured_title_calls[0]
    # The summarization instruction is in the user message, not the persona system prompt.
    messages: list[dict] = title_call.get("messages", [])
    assert messages, "auto-title call must include messages"
    user_content: str = messages[-1].get("content", "")
    assert len(user_content) < 2000
    assert "word" in user_content.lower() or "title" in user_content.lower() or "summarize" in user_content.lower()
