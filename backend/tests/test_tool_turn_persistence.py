"""Structured tool-turn persistence + replay (full-conversation caching).

A tool round-trip is stored as hidden ``content_json`` rows and replayed into the
LLM history on the next turn, so the whole tool exchange stays in the cached
prompt prefix instead of being discarded.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.sqlite import SqliteRepository
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    from .conftest import seed_users
    await seed_users(r._conn, (2, "bob"))
    try:
        yield r
    finally:
        await r.close()


class _ToolThenTextLLM:
    """Fires one tool cycle (preamble + structured rows) then returns a reply.

    Records the ``messages`` passed on each turn so a test can assert the prior
    tool exchange is replayed.
    """

    def __init__(self) -> None:
        self.turns: list[list] = []
        self.fire_tool = True

    async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                  model=None, max_tokens=None, cache=False,
                                  on_delta=None, on_preamble=None,
                                  on_tool_cycle=None, **kwargs):
        self.turns.append(list(messages))
        if self.fire_tool:
            self.fire_tool = False
            if on_preamble is not None:
                await on_preamble("Let me check the objectives.")
            if on_tool_cycle is not None:
                await on_tool_cycle(
                    [{"type": "tool_use", "id": "tu-1", "name": "get_objectives_overview",
                      "input": {"course_run_slug": "test-imported"}}],
                    [{"type": "tool_result", "tool_use_id": "tu-1", "content": "{...}"}],
                )
        return "Here is what I suggest."


def _make_service(repo: SqliteRepository, llm) -> ChatService:
    return ChatService(
        repo=repo,
        llm=llm,
        runner=None,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
    )


async def test_tool_cycle_persists_structured_hidden_rows(repo: SqliteRepository) -> None:
    llm = _ToolThenTextLLM()
    service = _make_service(repo, llm)
    await repo.ensure_session("mentor-standalone-p", kind="mentor_standalone", user_id=2)

    await service.on_chat_message(
        conv_id="mentor-standalone-p", content="what next?",
        user=UserRef(id=2, username="bob"),
    )

    msgs = await repo.list_messages("mentor-standalone-p")
    structured = [m for m in msgs if m.content_json is not None]
    # One assistant tool_use row and one user tool_result row, both hidden.
    assert len(structured) == 2
    assert all(m.hidden for m in structured)
    assistant_row = next(m for m in structured if m.role == "assistant")
    user_row = next(m for m in structured if m.role == "user")
    assert json.loads(assistant_row.content_json)[0]["type"] == "tool_use"
    assert json.loads(user_row.content_json)[0]["type"] == "tool_result"

    # The visible turns are the user question, the preamble, and the final reply.
    visible = [m for m in msgs if m.content_json is None]
    assert [m.content for m in visible] == [
        "what next?", "Let me check the objectives.", "Here is what I suggest.",
    ]


async def test_next_turn_replays_tool_exchange_into_history(repo: SqliteRepository) -> None:
    llm = _ToolThenTextLLM()
    service = _make_service(repo, llm)
    await repo.ensure_session("mentor-standalone-r", kind="mentor_standalone", user_id=2)

    await service.on_chat_message(
        conv_id="mentor-standalone-r", content="turn one",
        user=UserRef(id=2, username="bob"),
    )
    await service.on_chat_message(
        conv_id="mentor-standalone-r", content="turn two",
        user=UserRef(id=2, username="bob"),
    )

    # The second turn's history must replay the prior tool_use / tool_result blocks.
    second_history = llm.turns[1]
    tool_use_msgs = [
        m for m in second_history
        if isinstance(m["content"], list)
        and any(b.get("type") == "tool_use" for b in m["content"])
    ]
    tool_result_msgs = [
        m for m in second_history
        if isinstance(m["content"], list)
        and any(b.get("type") == "tool_result" for b in m["content"])
    ]
    assert len(tool_use_msgs) == 1
    assert len(tool_result_msgs) == 1
    assert tool_use_msgs[0]["content"][0]["id"] == "tu-1"
