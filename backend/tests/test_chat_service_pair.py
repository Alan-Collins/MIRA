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
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

from mira.execution.types import RunResult
from mira.llm.base import MaxTokensExceededError
from mira.orchestration.chat_service import ChatService
from mira.auth.models import UserRef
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
    focus: str = "medium",
    starter_code: str | None = "# starter\nprint('hello')",
    starter_code_language: str | None = None,
    manager_prompt: str | None = None,
    hidden_tests: str | None = None,
) -> Exercise:
    return Exercise(
        id=1,
        kind="pair_coding",
        title="Test Exercise",
        description="Build a linked list",
        manager_prompt=manager_prompt,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        mode=mode,
        focus=focus,
        starter_code=starter_code,
        starter_code_language=starter_code_language,
        hidden_tests=hidden_tests,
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

    async def has_any_mentor_messages(self, user_id: str) -> bool:
        return True


class FakeExerciseRepo:
    def __init__(self, exercise: Exercise | None) -> None:
        self._exercise = exercise

    async def get(self, exercise_id: int) -> Exercise | None:
        return self._exercise


class FakeEvidenceRepo:
    def __init__(self) -> None:
        self.hidden_test_runs: list[dict[str, Any]] = []

    async def create_hidden_test_run(self, **kwargs: Any) -> Any:
        record = {"id": len(self.hidden_test_runs) + 1, **kwargs}
        self.hidden_test_runs.append(record)
        return SimpleNamespace(**record)


class FakeRunner:
    def __init__(self, result: RunResult | None = None) -> None:
        self._result = result or RunResult(stdout="ok", stderr="", exit_code=0)
        self.calls: list[tuple[str, str, str]] = []
        self.before_scripts: list[str | None] = []

    async def run(
        self, script: str, language: str, args: str = "", before_script: str | None = None
    ) -> RunResult:
        self.calls.append((script, language, args))
        self.before_scripts.append(before_script)
        if self._result.exit_code == 0 and "__MIRA_HIDDEN_OK_" in script:
            for line in script.splitlines():
                if "__MIRA_HIDDEN_OK_" in line:
                    tail = line.split("__MIRA_HIDDEN_OK_")[-1]
                    token = tail.split("'")[0].split('"')[0]
                    base = self._result.stdout
                    if base and not base.endswith("\n"):
                        base += "\n"
                    return RunResult(
                        stdout=f"{base}__MIRA_HIDDEN_OK_{token}\n",
                        stderr=self._result.stderr,
                        exit_code=0,
                    )
        return self._result


class ToolCallingLLM:
    def __init__(self, final_reply: str = "Hidden checks are done.") -> None:
        self.final_reply = final_reply
        self.tools_seen: list[list[dict[str, Any]]] = []
        self.tool_result: str | None = None

    async def complete(self, **kwargs: Any) -> str:
        return "Auto greeting"

    async def complete_with_tools(self, **kwargs: Any) -> str:
        tools = kwargs["tools"]
        self.tools_seen.append(tools)
        executor = kwargs["tool_executor"]
        self.tool_result = await executor("run_hidden_tests", {})
        return self.final_reply


class RecordingToolsLLM(ToolCallingLLM):
    async def complete_with_tools(self, **kwargs: Any) -> str:
        self.tools_seen.append(kwargs["tools"])
        return self.final_reply


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service(exercise: Exercise | None, llm_reply: str = "{}") -> tuple[ChatService, FakeWS, FakeRunner]:
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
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


def _make_tool_service(
    exercise: Exercise | None,
    *,
    runner_result: RunResult | None = None,
    llm: ToolCallingLLM | None = None,
) -> tuple[ChatService, FakeWS, FakeRunner, FakeEvidenceRepo, ToolCallingLLM]:
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    repo = FakeRepo()
    runner = FakeRunner(runner_result)
    conn_manager = ConnectionManager()
    tool_llm = llm or ToolCallingLLM()
    evidence_repo = FakeEvidenceRepo()
    service = ChatService(
        repo=repo,
        llm=tool_llm,
        runner=runner,
        prompt_loader=PromptLoader(prompts_dir),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        exercise_repo=FakeExerciseRepo(exercise),
        evidence_repo=evidence_repo,
    )
    ws = FakeWS()
    return service, ws, runner, evidence_repo, tool_llm


# ---------------------------------------------------------------------------
# on_join — starter code emission
# ---------------------------------------------------------------------------


async def test_join_emits_starter_code_when_exercise_has_it():
    ex = _make_exercise(starter_code="print('hello')")
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["content"] == "print('hello')"


async def test_join_emits_starter_code_with_bash_language_when_configured():
    ex = _make_exercise(starter_code="echo hello", starter_code_language="bash")
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["language"] == "bash"


async def test_join_emits_python_language_when_starter_code_language_is_none():
    ex = _make_exercise(starter_code="print('hi')", starter_code_language=None)
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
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
    await service.on_join(conv_id="pair-x", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    service._conns.register("pair-x", ws)
    await service.on_chat_message(conv_id="pair-x", content="write something")
    ws.sent.clear()

    # Reconnect: simulate a fresh join on same conv_id
    ws2 = FakeWS()
    await service.on_join(conv_id="pair-x", is_popup=False, parent_conv_id=None, user=None, ws=ws2, exercise_id=1)
    code_updates = [m for m in ws2.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["content"] == "print('ai code')"


async def test_reconnect_falls_back_to_starter_code_when_no_snapshot():
    """If no code has been emitted yet, on_join should still send starter code."""
    ex = _make_exercise(starter_code="# starter")
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-y", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["content"] == "# starter"


async def test_join_emits_empty_code_update_when_starter_code_is_none():
    """A blank starter still needs a code_update — it carries the editor language.

    The client's editor defaults to python and only ever changes on a code_update,
    so skipping the message on a blank starter left a bash exercise editing (and
    running) as python.
    """
    ex = _make_exercise(starter_code=None, starter_code_language="bash")
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["language"] == "bash"
    assert code_updates[0]["content"] == ""
    assert code_updates[0]["filename"] == "solution.sh"


async def test_join_emits_empty_python_code_update_when_starter_code_is_blank():
    ex = _make_exercise(starter_code="", starter_code_language=None)
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 1
    assert code_updates[0]["language"] == "python"
    assert code_updates[0]["content"] == ""


async def test_join_does_not_emit_code_update_when_no_exercise():
    service, ws, _ = _make_service(None)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 0


async def test_join_still_emits_history_snapshot():
    ex = _make_exercise()
    service, ws, _ = _make_service(ex)
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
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
    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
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
    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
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
    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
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
    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    ws.sent.clear()
    service._conns.register("pair-nav", ws)

    await service.on_chat_message(conv_id="pair-nav", content="Just talk")
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 0


async def test_navigator_mode_chat_does_not_auto_run_code():
    """Navigator emission saves + broadcasts code but must not execute it (note 37):
    the student has to click Run so the persona's 'what would this output?' question
    isn't answered by an automatic run."""
    ex = _make_exercise(mode="navigator")
    nav_reply = json.dumps({
        "response_message": "Here is the code",
        "code": {"language": "python", "content": "print('hi')", "args": ""},
    })
    service, ws, runner = _make_service(ex, llm_reply=nav_reply)
    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    ws.sent.clear()
    service._conns.register("pair-nav", ws)

    await service.on_chat_message(conv_id="pair-nav", content="Write the code")

    # Code is saved + broadcast, but never executed automatically.
    assert [m for m in ws.sent if m.get("type") == "code_update"]
    assert runner.calls == []
    assert [m for m in ws.sent if m.get("type") == "terminal_output"] == []
    # Snapshot persisted so a later student Run can execute it.
    assert await service._repo.get_code_snapshot("pair-nav") == ("python", "print('hi')")


async def test_navigator_retry_path_does_not_auto_run_code():
    """The truncation-retry path must match the normal path: no automatic run."""
    good_reply = json.dumps({
        "response_message": "Here's the fix.",
        "code": {"language": "python", "content": "print('ok')", "args": ""},
    })
    ex = _make_exercise(mode="navigator", starter_code=None)
    service, ws, runner = _make_service(ex)
    service._conns.register("pair-nav", ws)
    service._llm.complete.side_effect = [
        MaxTokensExceededError('{"response_message": "truncat'),
        good_reply,
    ]

    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    await service.on_chat_message(conv_id="pair-nav", content="write a function", user=None)

    assert [m for m in ws.sent if m.get("type") == "code_update"]
    assert runner.calls == []
    assert [m for m in ws.sent if m.get("type") == "terminal_output"] == []


async def test_student_run_code_executes_stored_navigator_snapshot():
    """After the persona writes code (no auto-run), a student Run executes it."""
    ex = _make_exercise(mode="navigator")
    nav_reply = json.dumps({
        "response_message": "Here is the code",
        "code": {"language": "python", "content": "print('hi')", "args": ""},
    })
    service, ws, runner = _make_service(ex, llm_reply=nav_reply)
    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    service._conns.register("pair-nav", ws)
    await service.on_chat_message(conv_id="pair-nav", content="Write the code")
    assert runner.calls == []
    ws.sent.clear()

    # Student clicks Run; the read-only editor resubmits the stored snapshot.
    lang, content = await service._repo.get_code_snapshot("pair-nav")
    await service.on_run_code(conv_id="pair-nav", language=lang, content=content, args="")

    assert runner.calls == [("print('hi')", "python", "")]
    assert [m for m in ws.sent if m.get("type") == "terminal_output"]


# ---------------------------------------------------------------------------
# on_chat_message — driver mode (AI guides with text, human writes code)
# ---------------------------------------------------------------------------


async def test_driver_mode_chat_emits_plain_text_message():
    ex = _make_exercise(mode="driver")
    service, ws, _ = _make_service(ex, llm_reply="Try using a for loop instead.")
    await service.on_join(conv_id="pair-drv", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    ws.sent.clear()
    service._conns.register("pair-drv", ws)

    await service.on_chat_message(conv_id="pair-drv", content="Here is my code change")
    chat_msgs = [m for m in ws.sent if m.get("type") == "chat_message"]
    assert any("for loop" in m["content"] for m in chat_msgs)


async def test_driver_mode_does_not_emit_code_update():
    ex = _make_exercise(mode="driver")
    service, ws, _ = _make_service(ex, llm_reply="Looks good, but consider edge cases.")
    await service.on_join(conv_id="pair-drv", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    ws.sent.clear()
    service._conns.register("pair-drv", ws)

    await service.on_chat_message(conv_id="pair-drv", content="I updated the loop")
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert len(code_updates) == 0


# ---------------------------------------------------------------------------
# Hidden test tool
# ---------------------------------------------------------------------------


async def test_hidden_test_tool_available_for_pair_coder_with_hidden_tests():
    ex = _make_exercise(
        mode="driver",
        starter_code="def add(a, b):\n    return a + b",
        hidden_tests="assert add(1, 2) == 3",
    )
    service, ws, _runner, _evidence_repo, llm = _make_tool_service(ex)
    await service.on_join(conv_id="pair-hidden", is_popup=False, parent_conv_id=None, user=UserRef(id=1, username="alice"), ws=ws, exercise_id=1)
    ws.sent.clear()
    service._conns.register("pair-hidden", ws)

    await service.on_chat_message(conv_id="pair-hidden", content="Can you check my solution?", user=UserRef(id=1, username="alice"))

    assert llm.tools_seen
    assert any(tool["name"] == "run_hidden_tests" for tool in llm.tools_seen[0])


async def test_hidden_test_tool_not_available_without_hidden_tests():
    ex = _make_exercise(mode="driver", hidden_tests=None)
    service, ws, _runner, _evidence_repo, llm = _make_tool_service(ex)
    await service.on_join(conv_id="pair-no-hidden", is_popup=False, parent_conv_id=None, user=UserRef(id=1, username="alice"), ws=ws, exercise_id=1)
    ws.sent.clear()
    service._conns.register("pair-no-hidden", ws)

    await service.on_chat_message(conv_id="pair-no-hidden", content="Can you check it?", user=UserRef(id=1, username="alice"))

    assert llm.tools_seen == []


async def test_hidden_test_tool_runs_privately_and_persists_success():
    ex = _make_exercise(
        mode="driver",
        starter_code="def add(a, b):\n    return a + b",
        hidden_tests="assert add(1, 2) == 3",
    )
    service, ws, runner, evidence_repo, llm = _make_tool_service(
        ex,
        runner_result=RunResult(stdout="secret pass\n", stderr="", exit_code=0),
    )
    await service.on_join(conv_id="pair-private-pass", is_popup=False, parent_conv_id=None, user=UserRef(id=1, username="alice"), ws=ws, exercise_id=1)
    ws.sent.clear()
    service._conns.register("pair-private-pass", ws)

    await service.on_chat_message(conv_id="pair-private-pass", content="Run the checks.", user=UserRef(id=1, username="alice"))

    assert len(runner.calls) == 1
    script, language, args = runner.calls[0]
    assert script.startswith(
        "# solution under test\n"
        "def add(a, b):\n    return a + b"
        "\n\n# hidden tests\n"
        "assert add(1, 2) == 3\n"
    )
    assert "__MIRA_HIDDEN_OK_" in script, "script must emit the pass sentinel after the tests"
    assert (language, args) == ("python", "")
    assert evidence_repo.hidden_test_runs[0]["status"] == "passed"
    assert evidence_repo.hidden_test_runs[0]["stdout"] == "secret pass\n"
    assert "secret pass" in (llm.tool_result or "")
    assert [m for m in ws.sent if m.get("type") == "terminal_output"] == []
    assert all("secret pass" not in m.get("content", "") for m in ws.sent)


async def test_hidden_test_tool_uses_current_code_snapshot_over_starter_code():
    ex = _make_exercise(
        mode="driver",
        starter_code="def add(a, b):\n    return 0",
        hidden_tests="assert add(1, 2) == 3",
    )
    service, ws, runner, _evidence_repo, _llm = _make_tool_service(
        ex,
        runner_result=RunResult(stdout="", stderr="", exit_code=0),
    )
    await service.on_join(conv_id="pair-current-code", is_popup=False, parent_conv_id=None, user=UserRef(id=1, username="alice"), ws=ws, exercise_id=1)
    await service._repo.save_code_snapshot(
        "pair-current-code",
        "python",
        "def add(a, b):\n    return a + b",
    )
    ws.sent.clear()
    service._conns.register("pair-current-code", ws)

    await service.on_chat_message(conv_id="pair-current-code", content="Run hidden checks.", user=UserRef(id=1, username="alice"))

    script = runner.calls[0][0]
    assert "return a + b" in script
    assert "return 0" not in script


async def test_code_change_message_persists_snapshot_for_hidden_tests():
    """A [CODE CHANGE] chat message persists the edited code as the snapshot, so a
    subsequent run_hidden_tests runs against it — without re-running the code."""
    ex = _make_exercise(
        mode="driver",
        starter_code="def add(a, b):\n    return 0",
        hidden_tests="assert add(1, 2) == 3",
    )
    service, ws, runner, _evidence_repo, _llm = _make_tool_service(
        ex,
        runner_result=RunResult(stdout="", stderr="", exit_code=0),
    )
    await service.on_join(conv_id="pair-codechange", is_popup=False, parent_conv_id=None, user=UserRef(id=1, username="alice"), ws=ws, exercise_id=1)
    ws.sent.clear()
    service._conns.register("pair-codechange", ws)

    await service.on_chat_message(
        conv_id="pair-codechange",
        content="[CODE CHANGE]\nI fixed it\n\n```python\ndef add(a, b):\n    return a + b\n```",
        user=UserRef(id=1, username="alice"),
    )

    # Snapshot now reflects the edited code.
    assert await service._repo.get_code_snapshot("pair-codechange") == (
        "python",
        "def add(a, b):\n    return a + b",
    )
    # The hidden-test run used the edited code, not the stale starter code.
    script = runner.calls[0][0]
    assert "return a + b" in script
    assert "return 0" not in script
    # The chat-borne edit must not re-run the solution (no CodeUpdate broadcast).
    assert [m for m in ws.sent if m.get("type") == "code_update"] == []


async def test_hidden_test_tool_runs_privately_and_persists_failure():
    ex = _make_exercise(
        mode="driver",
        starter_code="def split_words(text):\n    return text.split(' ')",
        hidden_tests=(
            'assert split_words("a  b") == ["a", "b"], '
            '"Expected repeated spaces to be ignored."'
        ),
    )
    service, ws, _runner, evidence_repo, llm = _make_tool_service(
        ex,
        runner_result=RunResult(
            stdout="",
            stderr="AssertionError: Expected repeated spaces to be ignored.\n",
            exit_code=1,
        ),
    )
    await service.on_join(conv_id="pair-private-fail", is_popup=False, parent_conv_id=None, user=UserRef(id=1, username="alice"), ws=ws, exercise_id=1)
    ws.sent.clear()
    service._conns.register("pair-private-fail", ws)

    await service.on_chat_message(conv_id="pair-private-fail", content="Run hidden checks.", user=UserRef(id=1, username="alice"))

    run = evidence_repo.hidden_test_runs[0]
    assert run["status"] == "failed"
    assert run["exit_code"] == 1
    assert "Expected repeated spaces" in run["stderr"]
    assert "Expected repeated spaces" in (llm.tool_result or "")
    assert [m for m in ws.sent if m.get("type") == "terminal_output"] == []
    visible_messages = [m for m in await service._repo.list_messages("pair-private-fail") if not m.hidden]
    assert all("Expected repeated spaces" not in m.content for m in visible_messages)


async def test_hidden_test_tool_reports_runner_busy_privately():
    ex = _make_exercise(
        mode="driver",
        starter_code="print('hi')",
        hidden_tests="assert True",
    )
    service, ws, _runner, evidence_repo, llm = _make_tool_service(
        ex,
        runner_result=RunResult(stdout="", stderr="code runner busy — queue full", exit_code=1),
    )
    await service.on_join(conv_id="pair-hidden-busy", is_popup=False, parent_conv_id=None, user=UserRef(id=1, username="alice"), ws=ws, exercise_id=1)
    ws.sent.clear()
    service._conns.register("pair-hidden-busy", ws)

    await service.on_chat_message(conv_id="pair-hidden-busy", content="Check it.", user=UserRef(id=1, username="alice"))

    assert evidence_repo.hidden_test_runs[0]["status"] == "runner_error"
    assert "temporarily busy" in (llm.tool_result or "")
    assert [m for m in ws.sent if m.get("type") == "terminal_output"] == []


async def test_hidden_test_tool_reports_timeout_privately():
    ex = _make_exercise(
        mode="driver",
        starter_code="print('hi')",
        hidden_tests="assert True",
    )
    service, ws, _runner, evidence_repo, llm = _make_tool_service(
        ex,
        runner_result=RunResult(stdout="", stderr="Execution timed out.", exit_code=1),
    )
    await service.on_join(conv_id="pair-hidden-timeout", is_popup=False, parent_conv_id=None, user=UserRef(id=1, username="alice"), ws=ws, exercise_id=1)
    ws.sent.clear()
    service._conns.register("pair-hidden-timeout", ws)

    await service.on_chat_message(conv_id="pair-hidden-timeout", content="Check it.", user=UserRef(id=1, username="alice"))

    assert evidence_repo.hidden_test_runs[0]["status"] == "timeout"
    assert "timed out" in (llm.tool_result or "").lower()
    assert [m for m in ws.sent if m.get("type") == "terminal_output"] == []


async def test_hidden_test_tool_not_offered_to_ta_office_hours():
    service, ws, _runner, _evidence_repo, llm = _make_tool_service(
        None,
        llm=RecordingToolsLLM(final_reply=json.dumps({
            "response_message": "hello",
            "code": {"language": "none", "content": "", "args": ""},
        })),
    )
    await service.on_join(
        conv_id="office_hours-hidden-guard",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    service._conns.register("office_hours-hidden-guard", ws)

    await service.on_chat_message(
        conv_id="office_hours-hidden-guard",
        content="Can you help?",
        user=UserRef(id=1, username="alice"),
    )

    assert llm.tools_seen == []


async def test_hidden_test_tool_not_offered_to_mentor_popup():
    service, ws, _runner, _evidence_repo, llm = _make_tool_service(
        None,
        llm=RecordingToolsLLM(final_reply="Mentor response"),
    )
    await service.on_join(
        conv_id="mentor-hidden-guard",
        is_popup=True,
        parent_conv_id="pair-hidden-guard",
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    service._conns.register("mentor-hidden-guard", ws)

    await service.on_chat_message(
        conv_id="mentor-hidden-guard",
        content="Can you debrief?",
        user=UserRef(id=1, username="alice"),
    )

    tool_names = {tool["name"] for batch in llm.tools_seen for tool in batch}
    assert tool_names == {"get_material_section"}
    assert "run_hidden_tests" not in tool_names


async def test_hidden_test_tool_not_offered_to_mentor_standalone():
    service, ws, _runner, _evidence_repo, llm = _make_tool_service(
        None,
        llm=RecordingToolsLLM(final_reply="Mentor response"),
    )
    await service.on_join(
        conv_id="mentor-standalone-hidden-guard",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=7, username="alice"),
        ws=ws,
    )
    service._conns.register("mentor-standalone-hidden-guard", ws)

    await service.on_chat_message(
        conv_id="mentor-standalone-hidden-guard",
        content="Can you advise me?",
        user=UserRef(id=7, username="alice"),
    )

    assert llm.tools_seen
    assert all(
        tool["name"] != "run_hidden_tests"
        for tool_list in llm.tools_seen
        for tool in tool_list
    )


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
# on_run_code — the exercise, not the client, decides the language
# ---------------------------------------------------------------------------


async def test_on_run_code_uses_exercise_language_over_client_language():
    """A client claiming 'python' on a bash exercise must not run through python3."""
    ex = _make_exercise(starter_code=None, starter_code_language="bash")
    service, ws, runner = _make_service(ex)
    service._session_exercise["pair-abc"] = ex
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="python", content="echo hi", args="")
    assert runner.calls[0][1] == "bash"
    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert code_updates[0]["language"] == "bash"
    assert code_updates[0]["filename"] == "solution.sh"


async def test_on_run_code_keeps_client_language_when_exercise_declares_none():
    ex = _make_exercise(starter_code_language=None)
    service, ws, runner = _make_service(ex)
    service._session_exercise["pair-abc"] = ex
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="bash", content="echo hi", args="")
    assert runner.calls[0][1] == "bash"


async def test_on_run_code_keeps_client_language_when_session_has_no_exercise():
    service, ws, runner = _make_service(None)
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="bash", content="echo hi", args="")
    assert runner.calls[0][1] == "bash"


# ---------------------------------------------------------------------------
# before_script (sandbox setup) on run_code
# ---------------------------------------------------------------------------


async def test_run_code_threads_before_script_to_runner():
    ex = _make_exercise()
    object.__setattr__(ex, "before_script", "mkdir data\n")
    service, ws, runner = _make_service(ex)
    service._session_exercise["pair-abc"] = ex
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="python", content="print(1)", args="")
    assert runner.before_scripts == ["mkdir data\n"]


async def test_run_code_without_before_script_passes_none():
    ex = _make_exercise()
    service, ws, runner = _make_service(ex)
    service._session_exercise["pair-abc"] = ex
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="python", content="print(1)", args="")
    assert runner.before_scripts == [None]


async def test_setup_failure_shows_generic_message_and_no_terminal_output():
    from mira.execution.types import SETUP_FAILED_MARKER

    ex = _make_exercise()
    object.__setattr__(ex, "before_script", "exit 7\n")
    setup_failed = RunResult(
        stdout="", stderr=f"permission denied\n{SETUP_FAILED_MARKER}\n", exit_code=7
    )
    service, ws, _ = _make_service(ex)
    service._runner = FakeRunner(setup_failed)
    service._session_exercise["pair-abc"] = ex
    service._conns.register("pair-abc", ws)

    await service.on_run_code(conv_id="pair-abc", language="python", content="print(1)", args="")

    systems = [m for m in ws.sent if m.get("type") == "system"]
    assert any("setup failed" in m["content"].lower() for m in systems)
    # Setup script text/output must never reach the student.
    assert not any("permission denied" in str(m) for m in ws.sent)
    assert SETUP_FAILED_MARKER not in str(ws.sent)
    # Student script output is suppressed on setup failure.
    assert [m for m in ws.sent if m.get("type") == "terminal_output"] == []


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

    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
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
    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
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

    await service.on_join(conv_id="pair-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)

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

    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    await service.on_chat_message(conv_id="pair-nav", content="write a function", user=None)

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

    await service.on_join(conv_id="pair-nav", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)
    await service.on_chat_message(conv_id="pair-nav", content="write me something long", user=None)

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


async def test_display_content_hides_scratchpad_from_json_assistant_turns():
    """The persona's private scratchpad note must never surface in the UI
    snapshot or student-facing transcript — only response_message does."""
    import json as _json

    from mira.orchestration.chat_service import _display_content, _format_transcript
    from mira.storage.base import Message

    raw = _json.dumps({
        "response_message": "I think this loop is fine?",
        "code": {"language": "python", "content": "for i in range(len(xs) + 1): ...", "args": ""},
        "scratchpad": "Planted an off-by-one; keep defending it until the TA spots it.",
    })
    msg = Message(role="assistant", content=raw, ts="2024-01-01T00:00:00", hidden=False)
    for kind in ("student", "pair_coder"):
        result = _display_content(kind, msg)
        assert result == "I think this loop is fine?"
    transcript = _format_transcript([msg])
    assert "Planted an off-by-one" not in transcript
    assert "I think this loop is fine?" in transcript


# ---------------------------------------------------------------------------
# Hidden test source in the system prompt
# ---------------------------------------------------------------------------


_HIDDEN_SRC = "assert add(1, 2) == 3, 'addition is wrong'"


def test_pair_driver_system_includes_hidden_test_source():
    ex = _make_exercise(mode="driver", hidden_tests=_HIDDEN_SRC)
    service, _ws, _runner = _make_service(ex)
    service._session_exercise["pair-abc"] = ex
    system = service._render_pair_system("pair-abc")
    assert "These are the exercise's private hidden tests" in system
    assert _HIDDEN_SRC in system


def test_pair_navigator_system_includes_hidden_test_source():
    ex = _make_exercise(mode="navigator", hidden_tests=_HIDDEN_SRC)
    service, _ws, _runner = _make_service(ex)
    service._session_exercise["pair-abc"] = ex
    system = service._render_pair_system("pair-abc")
    assert "These are the exercise's private hidden tests" in system
    assert _HIDDEN_SRC in system


def test_pair_system_omits_block_when_no_hidden_tests():
    ex = _make_exercise(mode="driver", hidden_tests=None)
    service, _ws, _runner = _make_service(ex)
    service._session_exercise["pair-abc"] = ex
    system = service._render_pair_system("pair-abc")
    assert "These are the exercise's private hidden tests" not in system


def test_broken_code_system_includes_hidden_test_source():
    ex = _make_exercise(mode="driver", hidden_tests=_HIDDEN_SRC)
    object.__setattr__(ex, "kind", "broken_code")
    service, _ws, _runner = _make_service(ex)
    service._session_exercise["bc-abc"] = ex
    system = service._render_broken_code_system("bc-abc")
    assert "These are the exercise's private hidden tests" in system
    assert _HIDDEN_SRC in system


def test_broken_code_system_omits_block_when_no_hidden_tests():
    ex = _make_exercise(mode="driver", hidden_tests=None)
    object.__setattr__(ex, "kind", "broken_code")
    service, _ws, _runner = _make_service(ex)
    service._session_exercise["bc-abc"] = ex
    system = service._render_broken_code_system("bc-abc")
    assert "These are the exercise's private hidden tests" not in system


# ---------------------------------------------------------------------------
# Chat attachments — the server composes code and run output into the message
# ---------------------------------------------------------------------------


async def test_chat_attachments_compose_into_the_stored_message():
    ex = _make_exercise(starter_code=None)
    service, ws, _ = _make_service(ex, llm_reply="sure")
    service._conns.register("pair-att", ws)
    await service.on_join(conv_id="pair-att", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)

    await service.on_chat_message(
        conv_id="pair-att",
        content="does this look right?",
        code="x = 1",
        code_language="python",
        terminal_output="NameError: x",
    )

    stored = [m for m in await service._repo.list_messages("pair-att") if m.role == "user"]
    body = stored[-1].content
    assert body.startswith("[TERMINAL OUTPUT]\n")
    assert "[CODE CHANGE]\ndoes this look right?" in body
    assert "```python\nx = 1\n```" in body
    assert "NameError: x" in body


async def test_chat_attachment_code_is_saved_as_the_session_snapshot():
    ex = _make_exercise(starter_code=None)
    service, ws, _ = _make_service(ex, llm_reply="sure")
    service._conns.register("pair-snap", ws)
    await service.on_join(conv_id="pair-snap", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)

    await service.on_chat_message(
        conv_id="pair-snap", content="here", code="y = 2", code_language="python"
    )

    assert service._code_state["pair-snap"] == ("python", "y = 2")


async def test_chat_message_without_attachments_is_stored_verbatim():
    ex = _make_exercise(starter_code=None)
    service, ws, _ = _make_service(ex, llm_reply="sure")
    service._conns.register("pair-plain", ws)
    await service.on_join(conv_id="pair-plain", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)

    await service.on_chat_message(conv_id="pair-plain", content="just a question")

    stored = [m for m in await service._repo.list_messages("pair-plain") if m.role == "user"]
    assert stored[-1].content == "just a question"


async def test_oversized_terminal_attachment_is_clipped_not_refused():
    ex = _make_exercise(starter_code=None)
    service, ws, _ = _make_service(ex, llm_reply="sure")
    service._conns.register("pair-clip", ws)
    await service.on_join(conv_id="pair-clip", is_popup=False, parent_conv_id=None, user=None, ws=ws, exercise_id=1)

    await service.on_chat_message(
        conv_id="pair-clip", content="what happened?", terminal_output="START" + "n" * 6000 + "END"
    )

    stored = [m for m in await service._repo.list_messages("pair-clip") if m.role == "user"]
    body = stored[-1].content
    assert "characters omitted" in body
    assert "START" in body and "END" in body
    assert len(body) < 2500
