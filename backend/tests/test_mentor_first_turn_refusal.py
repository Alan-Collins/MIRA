"""A refused auto first turn never becomes the mentor's greeting.

MIRA opens a standalone mentor conversation by writing a hidden user turn of its
own (`_MENTOR_AUTO_FIRST_TURN`) and dispatching it, so the mentor speaks first.
In the 21 Sep UAT database the model answered that turn with a flat refusal —
"I'm sorry, but I cannot assist with that request." — in 3 of 9 sessions. The
seed is hidden, so the student opened their mentor chat to a refusal of a
question they never asked, and the transcript kept it.

Two defences, because they fail differently: the seed is reworded to read as a
stage direction rather than a bare command (the likely trigger), and a refusal
that still gets through is caught, retried once, and replaced with a plain
greeting if the retry refuses too. Only the second is provable from here.

The matcher has to be narrow in both directions: a real mentor opening that
happens to begin "I'm sorry to hear..." must survive, which is what the length
bound is for — every observed refusal was 49 characters and every real greeting
in that database was over 200.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from mira.auth.models import UserRef
from mira.orchestration import chat_service as chat_service_module
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.sqlite import SqliteRepository
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"

# Verbatim from the UAT database (message ids 862, 896 and 995 — byte-identical).
REFUSAL = "I'm sorry, but I cannot assist with that request."
GREETING = (
    "Hello — I can help you reason through course concepts, examine recent work, "
    "or plan what to practise next. What are you working on?"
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


def _service(repo: SqliteRepository, replies: list[str]) -> tuple[ChatService, AsyncMock]:
    """A mentor-capable service whose LLM returns `replies` in order."""
    llm = AsyncMock()
    calls = {"n": 0}

    async def _complete_with_tools(**kwargs):
        i = min(calls["n"], len(replies) - 1)
        calls["n"] += 1
        return replies[i]

    llm.complete_with_tools = AsyncMock(side_effect=_complete_with_tools)
    llm.complete = AsyncMock(return_value="A title")
    svc = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
    )
    return svc, llm


async def _repo(tmp_path: Path, conv_id: str) -> SqliteRepository:
    repo = SqliteRepository(tmp_path / "refusal.sqlite")
    await repo.connect()
    from .conftest import seed_users
    await seed_users(repo._conn, (1, "alice"))
    await repo.ensure_session(conv_id, "mentor_standalone", user_id=1)
    return repo


async def _flush_tasks() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


def _visible_assistant(messages) -> list:
    return [m for m in messages if m.role == "assistant" and not m.hidden and m.content_json is None]


# ---------------------------------------------------------------------------
# The matcher
# ---------------------------------------------------------------------------


def test_matcher_recognises_the_observed_refusal() -> None:
    assert chat_service_module._looks_like_refusal(REFUSAL)


def test_matcher_keeps_a_real_greeting() -> None:
    assert not chat_service_module._looks_like_refusal(GREETING)


def test_matcher_keeps_a_long_reply_that_opens_with_an_apology() -> None:
    """The false positive that would cost a student a real opening: a mentor that
    begins by sympathising. Length is what separates the two."""
    sympathetic = (
        "I'm sorry that assignment has been frustrating — it is one of the harder "
        "ones in the module, and the error you are describing usually comes from "
        "the shell expanding a variable before awk ever sees it. Bring me the "
        "command exactly as you ran it and we will take it apart together."
    )
    assert len(sympathetic) > 200
    assert not chat_service_module._looks_like_refusal(sympathetic)


def test_matcher_ignores_an_empty_reply() -> None:
    assert not chat_service_module._looks_like_refusal("")


# ---------------------------------------------------------------------------
# The seed
# ---------------------------------------------------------------------------


def test_seed_no_longer_reads_as_a_bare_instruction() -> None:
    """The reworded half of the fix. The old seed was an order with no content
    ("Do not quote or reference this instruction"), which is the shape of prompt
    a model is most likely to refuse."""
    seed = chat_service_module._MENTOR_AUTO_FIRST_TURN
    assert "Do not quote or reference this instruction." not in seed
    # What it still has to convey.
    assert "has not typed" in seed


# ---------------------------------------------------------------------------
# Catch and retry
# ---------------------------------------------------------------------------


async def test_a_refused_first_turn_is_retried_and_replaced(tmp_path) -> None:
    conv = "mentor-standalone-refused"
    repo = await _repo(tmp_path, conv)
    try:
        svc, llm = _service(repo, [REFUSAL, GREETING])
        await svc._send_auto_mentor_greeting(conv)
        await _flush_tasks()

        visible = _visible_assistant(await repo.list_messages(conv))
        assert len(visible) == 1, "the refusal must be replaced, not added to"
        assert visible[0].content == GREETING
        assert llm.complete_with_tools.await_count == 2
    finally:
        await repo.close()


async def test_a_second_refusal_falls_back_to_a_plain_greeting(tmp_path) -> None:
    conv = "mentor-standalone-refused-twice"
    repo = await _repo(tmp_path, conv)
    try:
        svc, llm = _service(repo, [REFUSAL, REFUSAL])
        await svc._send_auto_mentor_greeting(conv)
        await _flush_tasks()

        visible = _visible_assistant(await repo.list_messages(conv))
        assert len(visible) == 1
        assert visible[0].content == chat_service_module._MENTOR_FALLBACK_FIRST_TURN
        assert not chat_service_module._looks_like_refusal(visible[0].content)
        # Retried exactly once; a refusing model is not worth a third call.
        assert llm.complete_with_tools.await_count == 2
    finally:
        await repo.close()


async def test_a_normal_greeting_is_never_retried(tmp_path) -> None:
    conv = "mentor-standalone-fine"
    repo = await _repo(tmp_path, conv)
    try:
        svc, llm = _service(repo, [GREETING])
        await svc._send_auto_mentor_greeting(conv)
        await _flush_tasks()

        visible = _visible_assistant(await repo.list_messages(conv))
        assert len(visible) == 1
        assert visible[0].content == GREETING
        assert llm.complete_with_tools.await_count == 1
    finally:
        await repo.close()


async def test_the_corrected_transcript_is_pushed_to_an_open_tab(tmp_path) -> None:
    """The refusal has already streamed into the browser by the time it can be
    judged, so fixing only the stored rows would leave it on screen until reload.
    A fresh history snapshot is what replaces what the client already drew."""
    conv = "mentor-standalone-rebroadcast"
    repo = await _repo(tmp_path, conv)
    try:
        svc, _ = _service(repo, [REFUSAL, GREETING])
        ws = FakeWS()
        svc._conns.register(conv, ws)

        await svc._send_auto_mentor_greeting(conv)
        await _flush_tasks()

        snapshots = [m for m in ws.sent if m.get("type") == "history_snapshot"]
        assert snapshots, "no corrected snapshot was broadcast"
        messages = snapshots[-1]["messages"]
        assert [m["content"] for m in messages] == [GREETING]
        assert all(REFUSAL not in m["content"] for m in messages)
    finally:
        await repo.close()


async def test_a_retry_that_fails_outright_leaves_the_seed_for_the_next_join(tmp_path) -> None:
    """If the retry errors rather than refusing, persisting a canned greeting
    would mark the conversation as greeted and stop the next join re-firing it.
    Better to leave it ungreeted, which is the existing recovery path."""
    conv = "mentor-standalone-retry-died"
    repo = await _repo(tmp_path, conv)
    try:
        from mira.llm.base import LLMProviderError

        calls = {"n": 0}

        async def _complete_with_tools(**kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                return REFUSAL
            raise LLMProviderError("overloaded", status_code=529)

        svc, llm = _service(repo, [REFUSAL])
        llm.complete_with_tools = AsyncMock(side_effect=_complete_with_tools)

        await svc._send_auto_mentor_greeting(conv)
        await _flush_tasks()

        stored = await repo.list_messages(conv)
        assert _visible_assistant(stored) == [], "the refusal must still be removed"
        assert [m for m in stored if m.role == "user" and m.hidden], "seed must remain"
    finally:
        await repo.close()
