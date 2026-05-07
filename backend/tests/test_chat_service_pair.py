"""Chat service — pair coding scenarios.

Tests cover:
- Starter code emitted on join when exercise has starter_code
- No CodeUpdate emitted when starter_code is None/empty
- on_chat_message navigator mode: JSON reply → CodeUpdate + ServerChatMessage
- on_chat_message driver mode: plain text reply → ServerChatMessage, no CodeUpdate
- on_run_code: triggers TerminalOutput (code execution)
- Null code field in navigator reply is handled gracefully (no CodeUpdate)
- Auto greeting sent as hidden first turn on new pair coding session
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from mira.execution.types import RunResult
from mira.llm.anthropic_client import MaxTokensExceededError
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import ConversationRepository, Message, Session
from mira.storage.exercise_repository import Exercise
from mira.ws.connection_manager import ConnectionManager


# ---------------------------------------------------------------------------
# Helpers / stubs
# ---------------------------------------------------------------------------


def _make_exercise(
    mode: str = "driver",
    competence: str = "medium",
    starter_code: str | None = "# starter\nprint('hello')",
    starter_code_language: str | None = None,
    manager_prompt: str | None = None,
) -> Exercise:
    return Exercise(
        id=1,
        kind="pair_coding",
        title="Test Exercise",
        description="Build a linked list",
        manager_prompt=manager_prompt,
        topics=None,
        is_active=True,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        mode=mode,
        competence=competence,
        starter_code=starter_code,
        starter_code_language=starter_code_language,
    )


class FakeRepo(ConversationRepository):
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}
        self._snapshots: dict[str, tuple[str, str]] = {}

    async def ensure_session(self, conv_id: str, kind: str, parent_conv_id=None, user_id=None) -> Session:
        if conv_id not in self._sessions:
            self._sessions[conv_id] = Session(conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id, user_id=user_id, created_at="2024-01-01T00:00:00")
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


class FakeExerciseRepo:
    def __init__(self, exercise: Exercise | None) -> None:
        self._exercise = exercise

    async def get_active(self, kind: str) -> Exercise | None:
        if kind == "pair_coding":
            return self._exercise
        return None


class FakeRunner:
    def __init__(self, result: RunResult | None = None) -> None:
        self._result = result or RunResult(stdout="ok", stderr="", exit_code=0)
        self.calls: list[tuple[str, str, str]] = []

    async def run(self, script: str, language: str, args: str = "") -> RunResult:
        self.calls.append((script, language, args))
        return self._result


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service(exercise: Exercise | None, llm_reply: str = "{}") -> tuple[ChatService, FakeWS, FakeRunner]:
    prompts_dir = Path(__file__).resolve().parents[2] / "docs" / "prompts"
    repo = FakeRepo()
    runner = FakeRunner()
    conn_manager = ConnectionManager()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value=llm_reply)
    exercise_repo = FakeExerciseRepo(exercise)

    service = ChatService(
        repo=repo,
        llm=llm,
        runner=runner,
        prompt_loader=PromptLoader(prompts_dir),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        exercise_repo=exercise_repo,
    )
    ws = FakeWS()
    return service, ws, runner


# ---------------------------------------------------------------------------
# on_join — starter code emission
# ---------------------------------------------------------------------------


async def test_join_emits_starter_code_when_exercise_has_it():
    ex = _make_exercise(starter_code="print('hello')")
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["content"] == "print('hello')"


async def test_join_emits_starter_code_with_bash_language_when_configured():
    ex = _make_exercise(starter_code="echo hello", starter_code_language="bash")
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["language"] == "bash"


async def test_join_emits_python_language_when_starter_code_language_is_none():
    ex = _make_exercise(starter_code="print('hi')", starter_code_language=None)
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert code_updates[0]["language"] == "python"


# ---------------------------------------------------------------------------
# Code snapshot: persisted across reconnect
# ---------------------------------------------------------------------------


async def test_reconnect_restores_last_code_snapshot_instead_of_starter_code():
    """After AI writes code, a second on_join should emit the snapshot, not starter code."""
    ex = _make_exercise(starter_code="# starter", mode="navigator")
    service, ws, _ = _make_service(ex, llm_reply=json.dumps({
        "response_message": "Here you go",
        "code": {"language": "python", "content": "print('ai code')", "args": ""},
    }))
    # First session: join + chat (AI writes code)
    await service.on_join(conv_id="pair-x", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    service._conns.register("pair-x", ws)
    await service.on_chat_message(conv_id="pair-x", content="write something")
    ws.sent.clear()

    # Reconnect: simulate a fresh join on same conv_id
    ws2 = FakeWS()
    await service.on_join(conv_id="pair-x", is_popup=False, parent_conv_id=None, user_id=None, ws=ws2)
    code_updates = [m for m in ws2.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["content"] == "print('ai code')"


async def test_reconnect_falls_back_to_starter_code_when_no_snapshot():
    """If no code has been emitted yet, on_join should still send starter code."""
    ex = _make_exercise(starter_code="# starter")
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-y", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["content"] == "# starter"


async def test_join_does_not_emit_code_update_when_starter_code_is_none():
    ex = _make_exercise(starter_code=None)
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 0


async def test_join_does_not_emit_code_update_when_no_exercise():
    service, ws, _ = _make_service(None)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 0


async def test_join_still_emits_history_snapshot():
    ex = _make_exercise()
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    snapshots = [m for m in ws.sent if m.get("type") == "history_snapshot"]
    assert len(snapshots) == 1


# ---------------------------------------------------------------------------
# on_chat_message — navigator mode (AI writes code)
# ---------------------------------------------------------------------------


async def test_navigator_mode_chat_emits_code_update():
    ex = _make_exercise(mode="navigator")
    nav_reply = json.dumps({
        "response_message": "Here is the code",
        "code": {"language": "python", "content": "print('hi')", "args": ""},
    })
    service, ws, _ = _make_service(ex, llm_reply=nav_reply)
    # Join first to populate session exercise
    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    ws.sent.clear()

    conn_manager = service._conns
    conn_manager.register("pair-nav", ws)
    await service.on_chat_message(conv_id="pair-nav", content="Can you write the code?")

    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["content"] == "print('hi')"


async def test_navigator_mode_chat_emits_server_chat_message():
    ex = _make_exercise(mode="navigator")
    nav_reply = json.dumps({
        "response_message": "Done!",
        "code": {"language": "python", "content": "pass", "args": ""},
    })
    service, ws, _ = _make_service(ex, llm_reply=nav_reply)
    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    ws.sent.clear()
    service._conns.register("pair-nav", ws)

    await service.on_chat_message(conv_id="pair-nav", content="Write it please")
    chat_msgs = [m for m in ws.sent if m.get("type") == "chat_message"]
    assert any(m["content"] == "Done!" for m in chat_msgs)


async def test_navigator_mode_null_code_skips_code_update():
    ex = _make_exercise(mode="navigator")
    nav_reply = json.dumps({
        "response_message": "I am thinking",
        "code": None,
    })
    service, ws, _ = _make_service(ex, llm_reply=nav_reply)
    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    ws.sent.clear()
    service._conns.register("pair-nav", ws)

    await service.on_chat_message(conv_id="pair-nav", content="Think about it")
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 0


async def test_navigator_mode_language_none_skips_code_update():
    ex = _make_exercise(mode="navigator")
    nav_reply = json.dumps({
        "response_message": "No code yet",
        "code": {"language": "none", "content": "", "args": ""},
    })
    service, ws, _ = _make_service(ex, llm_reply=nav_reply)
    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    ws.sent.clear()
    service._conns.register("pair-nav", ws)

    await service.on_chat_message(conv_id="pair-nav", content="Just talk")
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 0


# ---------------------------------------------------------------------------
# on_chat_message — driver mode (AI guides with text, human writes code)
# ---------------------------------------------------------------------------


async def test_driver_mode_chat_emits_plain_text_message():
    ex = _make_exercise(mode="driver")
    service, ws, _ = _make_service(ex, llm_reply="Try using a for loop instead.")
    await service.on_join(conv_id="pair-drv", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    ws.sent.clear()
    service._conns.register("pair-drv", ws)

    await service.on_chat_message(conv_id="pair-drv", content="Here is my code change")
    chat_msgs = [m for m in ws.sent if m.get("type") == "chat_message"]
    assert any("for loop" in m["content"] for m in chat_msgs)


async def test_driver_mode_does_not_emit_code_update():
    ex = _make_exercise(mode="driver")
    service, ws, _ = _make_service(ex, llm_reply="Looks good, but consider edge cases.")
    await service.on_join(conv_id="pair-drv", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    ws.sent.clear()
    service._conns.register("pair-drv", ws)

    await service.on_chat_message(conv_id="pair-drv", content="I updated the loop")
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 0


# ---------------------------------------------------------------------------
# on_run_code
# ---------------------------------------------------------------------------


async def test_on_run_code_triggers_terminal_output():
    ex = _make_exercise()
    service, ws, runner = _make_service(ex)
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="python", content="print(42)", args="")
    terminal_outputs = [m for m in ws.sent if m.get("type") == "terminal_output"]
    assert len(terminal_outputs) == 1


async def test_on_run_code_passes_code_to_runner():
    ex = _make_exercise()
    service, ws, runner = _make_service(ex)
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="python", content="print(42)", args="")
    assert len(runner.calls) == 1
    assert runner.calls[0][0] == "print(42)"
    assert runner.calls[0][1] == "python"


async def test_on_run_code_emits_code_update():
    ex = _make_exercise()
    service, ws, runner = _make_service(ex)
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="python", content="x = 1", args="")
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["content"] == "x = 1"


# ---------------------------------------------------------------------------
# Filename in code_update and terminal stdin must match panel header
# ---------------------------------------------------------------------------


async def test_run_code_emits_solution_py_filename_for_python():
    ex = _make_exercise()
    service, ws, runner = _make_service(ex)
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="python", content="pass", args="")
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert code_updates[0]["filename"] == "solution.py"


async def test_run_code_emits_solution_sh_filename_for_bash():
    ex = _make_exercise()
    service, ws, runner = _make_service(ex)
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="bash", content="echo hi", args="")
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert code_updates[0]["filename"] == "solution.sh"


async def test_run_code_terminal_stdin_uses_solution_filename():
    ex = _make_exercise()
    service, ws, runner = _make_service(ex)
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="python", content="pass", args="")
    terminal = [m for m in ws.sent if m.get("type") == "terminal_output"][0]
    stdin_line = terminal["lines"][0]["text"]
    assert "solution.py" in stdin_line
    assert "question.py" not in stdin_line


# ---------------------------------------------------------------------------
# Auto greeting on new pair coding session
# ---------------------------------------------------------------------------


async def _flush_tasks() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


async def test_auto_greeting_sent_on_new_pair_session():
    """on_join() for a brand-new pair session triggers hidden greeting and AI reply."""
    nav_reply = json.dumps({
        "response_message": "Let's go!",
        "code": {"language": "none", "content": "", "args": ""},
    })
    ex = _make_exercise(mode="navigator", starter_code=None)
    service, ws, _ = _make_service(ex, llm_reply=nav_reply)
    service._conns.register("pair-abc", ws)

    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    await _flush_tasks()

    repo = service._repo
    msgs = await repo.list_messages("pair-abc")
    assert len(msgs) == 2
    assert msgs[0].role == "user"
    assert msgs[0].content == "Hi."
    assert msgs[0].hidden is True
    assert msgs[1].role == "assistant"
    assert msgs[1].hidden is False


async def test_auto_greeting_not_sent_on_pair_reconnect():
    """on_join() for a session that already has messages does NOT send another greeting."""
    ex = _make_exercise(mode="navigator", starter_code=None)
    service, ws, _ = _make_service(ex)

    repo = service._repo
    await repo.ensure_session("pair-abc", kind="pair_coder")
    await repo.append_message("pair-abc", "user", "Hi. Let's begin.", hidden=True)
    await repo.append_message("pair-abc", "assistant", json.dumps({
        "response_message": "Let's go!", "code": {"language": "none", "content": "", "args": ""},
    }))

    service._conns.register("pair-abc", ws)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    await _flush_tasks()

    msgs = await repo.list_messages("pair-abc")
    assert len(msgs) == 2


async def test_auto_greeting_hidden_not_in_history_snapshot():
    """History snapshot sent to client omits the hidden greeting."""
    nav_reply = json.dumps({
        "response_message": "Ready!",
        "code": {"language": "none", "content": "", "args": ""},
    })
    ex = _make_exercise(mode="navigator", starter_code=None)
    service, ws, _ = _make_service(ex, llm_reply=nav_reply)
    service._conns.register("pair-abc", ws)

    # Seed with hidden greeting + visible AI reply to simulate second join
    repo = service._repo
    await repo.ensure_session("pair-abc", kind="pair_coder")
    await repo.append_message("pair-abc", "user", "Hi. Let's begin.", hidden=True)
    await repo.append_message("pair-abc", "assistant", nav_reply)

    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)

    snapshot = next(m for m in ws.sent if m.get("type") == "history_snapshot")
    assert len(snapshot["messages"]) == 1
    assert snapshot["messages"][0]["role"] == "assistant"


# ---------------------------------------------------------------------------
# MaxTokensExceededError handling — navigator retry
# ---------------------------------------------------------------------------


async def test_navigator_retries_once_on_truncation():
    """pair_coder navigator mode retries with a correction message when truncated."""
    good_reply = json.dumps({
        "response_message": "Here's the fix.",
        "code": {"language": "python", "content": "print('ok')", "args": ""},
    })
    ex = _make_exercise(mode="navigator", starter_code=None)
    service, ws, _ = _make_service(ex)
    service._conns.register("pair-nav", ws)

    # First call truncates, second call succeeds.
    service._llm.complete.side_effect = [
        MaxTokensExceededError('{"response_message": "truncat'),
        good_reply,
    ]

    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    await service.on_chat_message(conv_id="pair-nav", content="write a function", user_id=None)

    # LLM was called twice (first truncation, then retry).
    assert service._llm.complete.call_count == 2

    # Retry messages include the correction user turn.
    retry_msgs = service._llm.complete.call_args_list[1].kwargs["messages"]
    last_user_turn = next(m for m in reversed(retry_msgs) if m["role"] == "user")
    assert "truncated" in last_user_turn["content"].lower()

    # The successful reply was broadcast to the client.
    chat_msgs = [m for m in ws.sent if m.get("type") == "chat_message"]
    assert any("Here's the fix." in m.get("content", "") for m in chat_msgs)


async def test_navigator_broadcasts_system_message_when_both_attempts_truncate():
    """If both initial call and retry truncate, a SystemMessage is sent to the client."""
    ex = _make_exercise(mode="navigator", starter_code=None)
    service, ws, _ = _make_service(ex)
    service._conns.register("pair-nav", ws)

    service._llm.complete.side_effect = MaxTokensExceededError('{"response_message": "cut')

    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user_id=None, ws=ws)
    await service.on_chat_message(conv_id="pair-nav", content="write me something long", user_id=None)

    system_msgs = [m for m in ws.sent if m.get("type") == "system"]
    assert any("too long" in m.get("content", "").lower() for m in system_msgs)


# ---------------------------------------------------------------------------
# _display_content — [TERMINAL OUTPUT] stripping
# ---------------------------------------------------------------------------


async def test_display_content_strips_terminal_output_block():
    from mira.orchestration.chat_service import _display_content
    from mira.storage.base import Message

    raw = "[TERMINAL OUTPUT]\n```\n42\n```\n\nwhy did this fail?"
    msg = Message(role="user", content=raw, ts="2024-01-01T00:00:00", hidden=False)
    result = _display_content("pair_coder", msg)
    assert "[TERMINAL OUTPUT]" not in result
    assert "why did this fail?" in result


async def test_display_content_strips_terminal_output_leaving_code_change():
    from mira.orchestration.chat_service import _display_content
    from mira.storage.base import Message

    raw = "[TERMINAL OUTPUT]\n```\nTraceback: error\n```\n\n[CODE CHANGE]\nmy fix\n\n```python\nx = 1\n```"
    msg = Message(role="user", content=raw, ts="2024-01-01T00:00:00", hidden=False)
    result = _display_content("pair_coder", msg)
    assert "[TERMINAL OUTPUT]" not in result
    assert "[CODE CHANGE]" in result


async def test_display_content_leaves_plain_user_message_unchanged():
    from mira.orchestration.chat_service import _display_content
    from mira.storage.base import Message

    raw = "what is recursion?"
    msg = Message(role="user", content=raw, ts="2024-01-01T00:00:00", hidden=False)
    result = _display_content("pair_coder", msg)
    assert result == raw
