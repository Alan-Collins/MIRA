"""Code playground (manager-only scratch runner) behavior.

The playground reuses the existing run_code / terminal_output path but has no
persona, no exercise, and no chat. It only needs:
- a conv_id prefix that maps to the ``playground`` kind
- ``on_run_code`` to execute against the Docker runner with no exercise bound
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mira.execution.types import RunResult
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry, kind_for_conv_id
from mira.storage.base import Message, Session
from mira.ws.connection_manager import ConnectionManager


class FakeRepo:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}
        self._snapshots: dict[str, tuple[str, str]] = {}

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None) -> Session:
        if conv_id not in self._sessions:
            self._sessions[conv_id] = Session(
                conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id, user_id=user_id
            )
        return self._sessions[conv_id]

    async def get_session(self, conv_id) -> Session | None:
        return self._sessions.get(conv_id)

    async def get_session_owner(self, conv_id) -> str | None:
        s = self._sessions.get(conv_id)
        return s.user_id if s else None

    async def list_messages(self, conv_id) -> list[Message]:
        return list(self._messages.get(conv_id, []))

    async def save_code_snapshot(self, conv_id, language, content) -> None:
        self._snapshots[conv_id] = (language, content)

    async def get_code_snapshot(self, conv_id) -> tuple[str, str] | None:
        return self._snapshots.get(conv_id)


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    async def run(self, script, language, args="", **kwargs) -> RunResult:
        self.calls.append((script, language, args))
        return RunResult(stdout="ok", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def test_kind_for_conv_id_maps_playground_prefix():
    assert kind_for_conv_id("playground-abc123") == "playground"


def _make_playground_service() -> tuple[ChatService, FakeWS, FakeRunner]:
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    runner = FakeRunner()
    service = ChatService(
        repo=FakeRepo(),
        llm=None,
        runner=runner,
        prompt_loader=PromptLoader(prompts_dir),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=None,
    )
    return service, FakeWS(), runner


async def test_playground_run_code_executes_without_exercise():
    service, ws, runner = _make_playground_service()
    service._conns.register("playground-abc", ws)

    await service.on_run_code(
        conv_id="playground-abc", language="python", content="print(42)", args=""
    )

    assert runner.calls == [("print(42)", "python", "")]
    terminal = [m for m in ws.sent if m.get("type") == "terminal_output"]
    assert len(terminal) == 1


async def test_playground_join_registers_and_sends_history_snapshot():
    service, ws, _ = _make_playground_service()

    joined = await service.on_join(
        conv_id="playground-abc",
        is_popup=False,
        parent_conv_id=None,
        user=None,
        ws=ws,
    )

    assert joined is True
    snapshots = [m for m in ws.sent if m.get("type") == "history_snapshot"]
    assert len(snapshots) == 1
    assert snapshots[0]["messages"] == []
