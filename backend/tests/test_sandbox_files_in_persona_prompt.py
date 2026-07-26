"""The sandbox file listing reaches the code personas' system prompts.

The listing is read once at join time from the cached row — never computed on a
turn — and rendered into the cacheable system prefix, so a persona knows which
files the student has before its opening line.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

from mira.execution.sandbox_listing import SandboxFile
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import Message, Session
from mira.storage.exercise_repository import Exercise
from mira.storage.exercise_sandbox_repository import SandboxListing
from mira.ws.connection_manager import ConnectionManager


class FakeRepo:
    def __init__(self) -> None:
        self.messages: list[Message] = []

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None):
        return Session(conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id)

    async def get_session(self, conv_id):
        return None

    async def get_session_owner(self, conv_id):
        return None

    async def set_session_exercise(self, conv_id, exercise_id):
        return None

    async def set_session_topic(self, conv_id, topic_uid):
        return None

    async def list_messages(self, conv_id):
        return list(self.messages)

    async def append_message(self, conv_id, role, content, hidden=False):
        msg = Message(
            role=role, content=content, ts="2024-01-01T00:00:00", hidden=hidden
        )
        self.messages.append(msg)
        return msg

    async def get_code_snapshot(self, conv_id):
        return None

    async def save_code_snapshot(self, conv_id, language, content):
        return None

    async def append_popup_marker_if_absent(self, parent_conv_id, conv_id):
        return None

    async def set_session_title(self, conv_id, title):
        return None


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data):
        self.sent.append(data)


class FakeRunner:
    async def run(self, script, language, args="", **kwargs):
        from mira.execution.types import RunResult
        return RunResult(stdout="", stderr="", exit_code=0)


class FakeSandboxRepo:
    def __init__(self, listing: SandboxListing | None) -> None:
        self._listing = listing
        self.gets = 0

    async def get(self, exercise_id):
        self.gets += 1
        return self._listing


def _exercise(kind: str = "pair_coding", **kwargs) -> Exercise:
    base = dict(
        id=1,
        kind=kind,
        title="T",
        description="Summarise the orders",
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        starter_code="# your code here",
        mode="driver",
        focus="medium",
    )
    base.update(kwargs)
    return Exercise(**base)


def _listing(**kwargs) -> SandboxListing:
    base = dict(
        exercise_id=1,
        files=[SandboxFile(name="orders.csv", size_bytes=2048)],
        notes={"orders.csv": "One row per order"},
        status="ok",
    )
    base.update(kwargs)
    return SandboxListing(**base)


def _service(exercise, listing):
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="ok")
    sandbox_repo = FakeSandboxRepo(listing)
    service = ChatService(
        repo=FakeRepo(),
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(prompts_dir),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=SimpleNamespace(get=AsyncMock(return_value=exercise)),
        exercise_sandbox_repo=sandbox_repo,
    )
    return service, llm, sandbox_repo


async def _join(service, conv_id):
    await service.on_join(
        conv_id=conv_id,
        is_popup=False,
        parent_conv_id=None,
        user=None,
        ws=FakeWS(),
        exercise_id=1,
    )


async def test_pair_system_prompt_lists_the_sandbox_files():
    service, _, _ = _service(_exercise(), _listing())
    await _join(service, "pair-1")
    system = service._render_pair_system("pair-1")
    assert "<sandbox_files>" in system
    assert "orders.csv (2.0 KB)" in system
    assert "One row per order" in system


async def test_navigator_system_prompt_lists_the_sandbox_files():
    service, _, _ = _service(_exercise(mode="navigator"), _listing())
    await _join(service, "pair-nav")
    assert "orders.csv" in service._render_pair_system("pair-nav")


async def test_broken_code_system_prompt_lists_the_sandbox_files():
    service, _, _ = _service(_exercise(kind="broken_code"), _listing())
    await _join(service, "broken-code-1")
    assert "orders.csv" in service._render_broken_code_system("broken-code-1")


async def test_no_block_when_the_exercise_has_no_sandbox_files():
    service, _, _ = _service(_exercise(), _listing(files=[], notes={}))
    await _join(service, "pair-2")
    assert "<sandbox_files>" not in service._render_pair_system("pair-2")


async def test_no_block_when_no_listing_has_been_computed():
    service, _, _ = _service(_exercise(), None)
    await _join(service, "pair-3")
    assert "<sandbox_files>" not in service._render_pair_system("pair-3")


async def test_prompt_renders_without_a_sandbox_repo_wired():
    """Older wiring (and most unit tests) pass no sandbox repo at all."""
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    llm = AsyncMock()
    service = ChatService(
        repo=FakeRepo(),
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(prompts_dir),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=SimpleNamespace(get=AsyncMock(return_value=_exercise())),
    )
    await _join(service, "pair-4")
    assert "<sandbox_files>" not in service._render_pair_system("pair-4")


async def test_listing_is_read_once_at_join_not_per_turn():
    """Rendering a system prompt must never hit the database."""
    service, _, sandbox_repo = _service(_exercise(), _listing())
    await _join(service, "pair-5")
    reads_after_join = sandbox_repo.gets
    service._render_pair_system("pair-5")
    service._render_pair_system("pair-5")
    assert sandbox_repo.gets == reads_after_join == 1


async def test_greeting_prompt_already_carries_the_listing():
    """The opening line is generated from the same system prompt, so the persona
    can mention the files before the student's first real turn."""
    service, llm, _ = _service(_exercise(), _listing())
    await _join(service, "pair-6")
    await service._send_auto_pair_greeting("pair-6")
    system = llm.complete.await_args.kwargs["system"]
    assert "orders.csv" in system
