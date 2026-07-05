"""Reliability of auto first turns (session 4, bug 1).

Two failure modes are covered:

1. A prior greeting attempt seeded the hidden turn but its LLM call died, so the
   conversation is stuck with a hidden seed and no assistant reply. A later join
   must re-fire the greeting (the trigger is "no assistant message yet", not "no
   stored messages"), while the in-flight lock still prevents two simultaneous
   joins from producing two replies.

2. The greeting LLM call hits a transient ``APIError``. A bounded retry recovers
   silently; if every retry fails, the retryable connection notice is broadcast
   so the UI is not silently dead, and the seed is left in place so the next join
   tries again.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
from anthropic import APIError

from mira.auth.models import UserRef
from mira.orchestration import chat_service as chat_service_module
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.sqlite import SqliteRepository
from mira.ws.connection_manager import ConnectionManager
from mira.ws.protocol import SystemMessage

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"

_GREETING_JSON = '{"response_message": "Hi!", "code": {"language": "none", "content": "", "args": ""}}'


def _api_error() -> APIError:
    return APIError(
        "overloaded",
        request=httpx.Request("POST", "https://api.anthropic.com"),
        body=None,
    )


class FakeRunner:
    async def run(self, script, language, args=""):
        from mira.execution.types import RunResult
        return RunResult(stdout="", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _service(repo: SqliteRepository, llm) -> ChatService:
    return ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
    )


async def _seeded_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "greet.sqlite")
    await repo.connect()
    from .conftest import seed_users
    await seed_users(repo._conn, (1, "alice"))
    return repo


async def test_greeting_refires_when_seed_exists_but_no_assistant(tmp_path) -> None:
    """A conv whose only message is a hidden greeting seed (previous attempt died)
    must still produce the assistant greeting on the next fire."""
    repo = await _seeded_repo(tmp_path)
    try:
        await repo.ensure_session("office_hours-stuck", "student", user_id=1)
        # Simulate a claim that seeded the hidden turn but whose LLM call never
        # landed an assistant reply.
        await repo.append_message("office_hours-stuck", "user", "Hi, how can I help?", hidden=True)

        llm = AsyncMock()
        llm.complete = AsyncMock(return_value=_GREETING_JSON)
        svc = _service(repo, llm)

        await svc._send_auto_greeting("office_hours-stuck")

        stored = await repo.list_messages("office_hours-stuck")
        assert [m for m in stored if m.role == "user" and m.hidden]  # seed still there, not duplicated
        assert len([m for m in stored if m.role == "user" and m.hidden]) == 1
        assert [m for m in stored if m.role == "assistant"], "greeting must re-fire and add an assistant reply"
        assert llm.complete.await_count == 1
    finally:
        await repo.close()


async def test_greeting_retries_on_api_error_then_succeeds(tmp_path, monkeypatch) -> None:
    """Two transient APIErrors then a success yields exactly one assistant reply."""
    monkeypatch.setattr(chat_service_module, "_GREETING_RETRY_BACKOFF", (0.0, 0.0))
    repo = await _seeded_repo(tmp_path)
    try:
        await repo.ensure_session("office_hours-retry", "student", user_id=1)

        calls = {"n": 0}

        async def flaky_complete(**kwargs):
            calls["n"] += 1
            if calls["n"] <= 2:
                raise _api_error()
            return _GREETING_JSON

        llm = AsyncMock()
        llm.complete = flaky_complete
        svc = _service(repo, llm)

        await svc._send_auto_greeting("office_hours-retry")

        stored = await repo.list_messages("office_hours-retry")
        assert len([m for m in stored if m.role == "assistant"]) == 1
        assert len([m for m in stored if m.role == "user" and m.hidden]) == 1
        assert calls["n"] == 3
    finally:
        await repo.close()


async def test_greeting_broadcasts_notice_when_all_retries_fail(tmp_path, monkeypatch) -> None:
    """When every greeting attempt fails, the retryable notice is broadcast and no
    assistant reply is persisted (so the next join re-fires)."""
    monkeypatch.setattr(chat_service_module, "_GREETING_RETRY_BACKOFF", (0.0, 0.0))
    repo = await _seeded_repo(tmp_path)
    try:
        await repo.ensure_session("office_hours-dead", "student", user_id=1)

        async def always_fail(**kwargs):
            raise _api_error()

        llm = AsyncMock()
        llm.complete = always_fail
        svc = _service(repo, llm)

        broadcasts: list[object] = []

        async def _record(_conv_id, msg):
            broadcasts.append(msg)

        svc._broadcast = _record  # type: ignore[assignment]

        await svc._send_auto_greeting("office_hours-dead")

        stored = await repo.list_messages("office_hours-dead")
        assert [m for m in stored if m.role == "assistant"] == []
        # Seed remains so the next join can retry.
        assert len([m for m in stored if m.role == "user" and m.hidden]) == 1
        retryable = [m for m in broadcasts if isinstance(m, SystemMessage) and m.retryable]
        assert retryable, f"expected a retryable connection notice, got {broadcasts}"
    finally:
        await repo.close()


async def test_join_refires_greeting_when_seed_present_no_assistant(tmp_path) -> None:
    """on_join must trigger the greeting when a seed row exists but no assistant reply."""
    repo = await _seeded_repo(tmp_path)
    try:
        await repo.ensure_session("office_hours-join", "student", user_id=1)
        await repo.append_message("office_hours-join", "user", "Hi, how can I help?", hidden=True)

        llm = AsyncMock()
        llm.complete = AsyncMock(return_value=_GREETING_JSON)
        svc = _service(repo, llm)
        ws = FakeWS()
        svc._conns.register("office_hours-join", ws)

        await svc.on_join(
            conv_id="office_hours-join", is_popup=False, parent_conv_id=None,
            user=UserRef(id=1, username="alice"), ws=ws,
        )
        import asyncio
        for _ in range(200):
            await asyncio.sleep(0.01)
            if llm.complete.await_count:
                break

        stored = await repo.list_messages("office_hours-join")
        assert [m for m in stored if m.role == "assistant"]
        assert llm.complete.await_count == 1
    finally:
        await repo.close()


async def test_join_does_not_greet_when_assistant_already_present(tmp_path) -> None:
    """A conv that already has an assistant reply must not greet again on join."""
    repo = await _seeded_repo(tmp_path)
    try:
        await repo.ensure_session("office_hours-done", "student", user_id=1)
        await repo.append_message("office_hours-done", "user", "Hi, how can I help?", hidden=True)
        await repo.append_message("office_hours-done", "assistant", _GREETING_JSON)

        llm = AsyncMock()
        llm.complete = AsyncMock(return_value=_GREETING_JSON)
        svc = _service(repo, llm)
        ws = FakeWS()
        svc._conns.register("office_hours-done", ws)

        await svc.on_join(
            conv_id="office_hours-done", is_popup=False, parent_conv_id=None,
            user=UserRef(id=1, username="alice"), ws=ws,
        )
        import asyncio
        for _ in range(20):
            await asyncio.sleep(0.01)

        assert llm.complete.await_count == 0
    finally:
        await repo.close()
