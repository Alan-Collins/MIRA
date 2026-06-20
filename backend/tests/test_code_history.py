"""Tests for code_history field in HistorySnapshot for pair_coder sessions.

Verifies that on_join populates the code_history from stored assistant messages so
that clients can reconstruct the full code evolution on session resume.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import ConversationRepository, Message, Session
from mira.storage.exercise_repository import Exercise
from mira.ws.connection_manager import ConnectionManager


# ---------------------------------------------------------------------------
# Helpers / stubs (same pattern as test_chat_service_pair.py)
# ---------------------------------------------------------------------------


def _make_exercise(mode: str = "navigator") -> Exercise:
    return Exercise(
        id=1,
        kind="pair_coding",
        title="Test",
        description=None,
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        mode=mode,
        focus="medium",
        starter_code=None,
        starter_code_language=None,
    )


def _make_broken_exercise(
    starter_code: str | None = "def sum_to(n):\n    return sum(range(n))\n",
) -> Exercise:
    return Exercise(
        id=2,
        kind="broken_code",
        title="Fix me",
        description=None,
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        mode="driver",
        focus="medium",
        starter_code=starter_code,
        starter_code_language="python",
    )


class FakeRepo(ConversationRepository):
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}
        self._snapshots: dict[str, tuple[str, str]] = {}

    async def ensure_session(self, conv_id: str, kind: str, parent_conv_id=None, user_id=None) -> Session:
        if conv_id not in self._sessions:
            self._sessions[conv_id] = Session(
                conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id,
                user_id=user_id, created_at="2024-01-01T00:00:00",
            )
        return self._sessions[conv_id]

    async def get_session(self, conv_id: str) -> Session | None:
        return self._sessions.get(conv_id)

    async def list_messages(self, conv_id: str) -> list[Message]:
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id: str, role: str, content: str, hidden: bool = False) -> Message:
        m = Message(role=role, content=content, ts="2024-01-01T00:00:00", hidden=hidden)
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def clear_messages(self, conv_id: str) -> None:
        self._messages.pop(conv_id, None)

    async def save_code_snapshot(self, conv_id: str, language: str, content: str) -> None:
        self._snapshots[conv_id] = (language, content)

    async def get_code_snapshot(self, conv_id: str) -> tuple[str, str] | None:
        return self._snapshots.get(conv_id)

    async def set_session_exercise(self, conv_id: str, exercise_id: int) -> None:
        pass


class FakeExerciseRepo:
    def __init__(self, exercise: Exercise | None) -> None:
        self._exercise = exercise

    async def get(self, exercise_id: int) -> Exercise | None:
        return self._exercise


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service(exercise: Exercise | None = None) -> tuple[ChatService, FakeRepo]:
    prompts_dir = Path(__file__).resolve().parents[2] / "docs" / "prompts"
    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="{}")
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=None,  # type: ignore[arg-type]
        prompt_loader=PromptLoader(prompts_dir),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=FakeExerciseRepo(exercise),
    )
    return service, repo


def _nav_reply(code_content: str, language: str = "python") -> str:
    return json.dumps({
        "response_message": "Here you go",
        "code": {"language": language, "content": code_content, "args": ""},
    })


def _nav_reply_no_code() -> str:
    return json.dumps({"response_message": "Still thinking", "code": None})


def _nav_reply_lang_none() -> str:
    return json.dumps({
        "response_message": "No code yet",
        "code": {"language": "none", "content": "", "args": ""},
    })


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_code_history_empty_when_no_messages():
    service, _ = _make_service(_make_exercise())
    ws = FakeWS()
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")
    assert snapshot["code_history"] == []


async def test_code_history_populated_from_stored_assistant_messages():
    service, repo = _make_service(_make_exercise())
    await repo.ensure_session("pair-abc", kind="pair_coder")
    await repo.append_message("pair-abc", "user", "write something", hidden=True)
    await repo.append_message("pair-abc", "assistant", _nav_reply("print('v1')"))
    await repo.append_message("pair-abc", "user", "change it")
    await repo.append_message("pair-abc", "assistant", _nav_reply("print('v2')"))

    ws = FakeWS()
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert len(snapshot["code_history"]) == 2
    assert snapshot["code_history"][0]["content"] == "print('v1')"
    assert snapshot["code_history"][1]["content"] == "print('v2')"
    assert snapshot["code_history"][0]["language"] == "python"


async def test_code_history_skips_messages_with_null_code():
    service, repo = _make_service(_make_exercise())
    await repo.ensure_session("pair-abc", kind="pair_coder")
    await repo.append_message("pair-abc", "assistant", _nav_reply_no_code())
    await repo.append_message("pair-abc", "assistant", _nav_reply("x = 1"))

    ws = FakeWS()
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert len(snapshot["code_history"]) == 1
    assert snapshot["code_history"][0]["content"] == "x = 1"


async def test_code_history_skips_messages_with_language_none():
    service, repo = _make_service(_make_exercise())
    await repo.ensure_session("pair-abc", kind="pair_coder")
    await repo.append_message("pair-abc", "assistant", _nav_reply_lang_none())
    await repo.append_message("pair-abc", "assistant", _nav_reply("y = 2"))

    ws = FakeWS()
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert len(snapshot["code_history"]) == 1
    assert snapshot["code_history"][0]["content"] == "y = 2"


async def test_code_history_preserves_timestamps():
    service, repo = _make_service(_make_exercise())
    await repo.ensure_session("pair-abc", kind="pair_coder")
    m = await repo.append_message("pair-abc", "assistant", _nav_reply("z = 3"))

    ws = FakeWS()
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert snapshot["code_history"][0]["ts"] == m.ts


async def test_code_history_supports_bash_language():
    service, repo = _make_service(_make_exercise())
    await repo.ensure_session("pair-abc", kind="pair_coder")
    await repo.append_message("pair-abc", "assistant", _nav_reply("echo hi", language="bash"))

    ws = FakeWS()
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert len(snapshot["code_history"]) == 1
    assert snapshot["code_history"][0]["language"] == "bash"


async def test_code_history_empty_for_student_session_without_code():
    """Student sessions with no JSON-encoded code messages produce an empty code_history."""
    service, repo = _make_service()
    await repo.ensure_session("office_hours-abc", kind="student")
    await repo.append_message("office_hours-abc", "assistant", "Hello student")

    ws = FakeWS()
    await service.on_join(conv_id="office_hours-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")
    assert snapshot["code_history"] == []


async def test_student_session_populates_code_history():
    """Student persona sessions should populate code_history from JSON-encoded assistant messages."""
    service, repo = _make_service()
    await repo.ensure_session("office_hours-abc", kind="student")
    await repo.append_message("office_hours-abc", "user", "write something", hidden=True)
    await repo.append_message("office_hours-abc", "assistant", _nav_reply("print('hello')"))
    await repo.append_message("office_hours-abc", "user", "change it")
    await repo.append_message("office_hours-abc", "assistant", _nav_reply("print('world')"))

    ws = FakeWS()
    await service.on_join(conv_id="office_hours-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert len(snapshot["code_history"]) == 2
    assert snapshot["code_history"][0]["content"] == "print('hello')"
    assert snapshot["code_history"][1]["content"] == "print('world')"
    assert snapshot["code_history"][0]["language"] == "python"


async def test_code_history_skips_non_driver_user_messages():
    """User messages that are not in [CODE CHANGE] format do not appear in code_history."""
    service, repo = _make_service(_make_exercise())
    await repo.ensure_session("pair-abc", kind="pair_coder")
    await repo.append_message("pair-abc", "user", _nav_reply("# user sent this by accident"))
    await repo.append_message("pair-abc", "assistant", _nav_reply("a = 1"))

    ws = FakeWS()
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert len(snapshot["code_history"]) == 1
    assert snapshot["code_history"][0]["content"] == "a = 1"


async def test_driver_session_extracts_code_from_user_messages():
    """Driver-mode user messages in [CODE CHANGE] format appear in code_history."""
    service, repo = _make_service(_make_exercise(mode="driver"))
    await repo.ensure_session("pair-abc", kind="pair_coder")
    repo._messages.setdefault("pair-abc", []).append(
        Message(role="user", content="[CODE CHANGE]\nfirst message\n\n```python\nprint('v1')\n```", ts="2024-01-01T00:00:01", hidden=False)
    )
    repo._messages["pair-abc"].append(
        Message(role="user", content="[CODE CHANGE]\nsecond message\n\n```python\nprint('v2')\n```", ts="2024-01-01T00:00:02", hidden=False)
    )

    ws = FakeWS()
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert len(snapshot["code_history"]) == 2
    assert snapshot["code_history"][0]["content"] == "print('v1')\n"
    assert snapshot["code_history"][1]["content"] == "print('v2')\n"
    assert snapshot["code_history"][0]["language"] == "python"


async def test_driver_history_sorted_by_timestamp():
    """Driver (user) and navigator (assistant) snapshots are merged in chronological order."""
    service, repo = _make_service(_make_exercise())
    await repo.ensure_session("pair-abc", kind="pair_coder")
    # User message with later timestamp stored first
    repo._messages.setdefault("pair-abc", []).append(
        Message(role="user", content="[CODE CHANGE]\nmsg\n\n```python\nx = 2\n```", ts="2024-01-01T00:00:02", hidden=False)
    )
    # Assistant message with earlier timestamp stored second
    repo._messages["pair-abc"].append(
        Message(role="assistant", content=_nav_reply("x = 1"), ts="2024-01-01T00:00:01")
    )

    ws = FakeWS()
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert len(snapshot["code_history"]) == 2
    assert snapshot["code_history"][0]["content"] == "x = 1"
    assert snapshot["code_history"][1]["content"] == "x = 2\n"
    assert snapshot["code_history"][0]["ts"] == "2024-01-01T00:00:01"
    assert snapshot["code_history"][1]["ts"] == "2024-01-01T00:00:02"


async def test_broken_code_resume_prepends_starter_snapshot():
    """A resumed broken-code session gets the buggy starter prepended as snapshot 0
    so the student can rewind history back to the original code."""
    service, repo = _make_service(_make_broken_exercise())
    await repo.ensure_session("broken-code-abc", kind="broken_code")
    repo._messages.setdefault("broken-code-abc", []).append(
        Message(role="assistant", content="Read the code first.", ts="2024-01-01T00:00:00", hidden=False)
    )
    repo._messages["broken-code-abc"].append(
        Message(role="user", content="[CODE CHANGE]\nfixed it\n\n```python\nreturn sum(range(n + 1))\n```", ts="2024-01-01T00:00:01", hidden=False)
    )

    ws = FakeWS()
    await service.on_join(conv_id="broken-code-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=2)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert len(snapshot["code_history"]) == 2
    # Starter is first, with a ts at the earliest message so the opening message
    # resolves to it and every edit sorts after it.
    assert snapshot["code_history"][0]["content"] == "def sum_to(n):\n    return sum(range(n))\n"
    assert snapshot["code_history"][0]["ts"] == "2024-01-01T00:00:00"
    assert snapshot["code_history"][1]["content"] == "return sum(range(n + 1))\n"


async def test_broken_code_resume_prepends_blank_when_no_starter():
    """With no starter code, the prepended snapshot is blank — clicking the opening
    message rewinds to an empty editor."""
    service, repo = _make_service(_make_broken_exercise(starter_code=None))
    await repo.ensure_session("broken-code-abc", kind="broken_code")
    repo._messages.setdefault("broken-code-abc", []).append(
        Message(role="assistant", content="Hi.", ts="2024-01-01T00:00:00", hidden=False)
    )

    ws = FakeWS()
    await service.on_join(conv_id="broken-code-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=2)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert len(snapshot["code_history"]) == 1
    assert snapshot["code_history"][0]["content"] == ""


async def test_broken_code_fresh_session_does_not_prepend_starter():
    """A fresh broken-code session (no stored messages) leaves code_history empty;
    the starter arrives via the separate code_update instead."""
    service, _ = _make_service(_make_broken_exercise())
    ws = FakeWS()
    await service.on_join(conv_id="broken-code-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=2)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")
    assert snapshot["code_history"] == []


async def test_navigator_user_messages_produce_no_spurious_entries():
    """Navigator user messages (plain text, no code block) do not appear in code_history."""
    service, repo = _make_service(_make_exercise(mode="navigator"))
    await repo.ensure_session("pair-abc", kind="pair_coder")
    await repo.append_message("pair-abc", "user", "Can you try again?")
    await repo.append_message("pair-abc", "user", "What about using a list instead?")
    await repo.append_message("pair-abc", "assistant", _nav_reply("result = []"))

    ws = FakeWS()
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)
    snapshot = next(m for m in ws.sent if m["type"] == "history_snapshot")

    assert len(snapshot["code_history"]) == 1
    assert snapshot["code_history"][0]["content"] == "result = []"
