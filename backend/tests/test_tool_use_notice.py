"""When a persona invokes a tool, a non-bubble system notice ("using <tool> to
<description>") is broadcast to the chat — surfacing the otherwise-hidden tool
call so users understand the pause and the persona's growing context.

These notices are live-only: they are broadcast, not persisted, so they do not
appear in the message table or on session resume (same as "Opened mentor chat").
"""

from __future__ import annotations

from pathlib import Path

import pytest

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService
from mira.orchestration.handlers import build_persona_handlers
from mira.orchestration.handlers.base import TOOL_NOTICES, NOTICE_EXEMPT_TOOLS
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.sqlite import SqliteRepository
from mira.ws.connection_manager import ConnectionManager
from mira.ws.protocol import SystemMessage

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


class _ToolUsingLLM:
    """Fires one tool use (driving on_tool_use, like the real loop) then replies."""

    def __init__(self, tool_name: str) -> None:
        self.tool_name = tool_name
        self.fired = False

    async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                  model=None, max_tokens=None, cache=False,
                                  on_delta=None, on_preamble=None,
                                  on_tool_cycle=None, on_tool_use=None, **kwargs):
        if not self.fired:
            self.fired = True
            if on_tool_use is not None:
                await on_tool_use(self.tool_name)
        return "Here is what I found."


def _make_service(repo: SqliteRepository, llm) -> ChatService:
    return ChatService(
        repo=repo,
        llm=llm,
        runner=None,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
    )


async def test_tool_use_broadcasts_system_notice(repo: SqliteRepository) -> None:
    llm = _ToolUsingLLM("list_student_exercises")
    service = _make_service(repo, llm)
    await repo.ensure_session("mentor-standalone-n", kind="mentor_standalone", user_id=2)

    broadcasts: list[object] = []

    async def _record(_conv_id: str, msg: object) -> None:
        broadcasts.append(msg)

    service._broadcast = _record  # type: ignore[assignment]

    await service.on_chat_message(
        conv_id="mentor-standalone-n", content="what have I done?",
        user=UserRef(id=2, username="bob"),
    )

    notices = [m for m in broadcasts if isinstance(m, SystemMessage)]
    assert any(
        m.content == "using list_student_exercises to look up your exercise history"
        for m in notices
    ), f"expected a tool-use notice, got: {[getattr(m, 'content', m) for m in notices]}"


async def test_unmapped_tool_broadcasts_no_notice(repo: SqliteRepository) -> None:
    # A tool with no TOOL_NOTICES entry stays silent rather than leaking a raw name.
    llm = _ToolUsingLLM("some_unmapped_tool")
    service = _make_service(repo, llm)
    await repo.ensure_session("mentor-standalone-u", kind="mentor_standalone", user_id=2)

    broadcasts: list[object] = []

    async def _record(_conv_id: str, msg: object) -> None:
        broadcasts.append(msg)

    service._broadcast = _record  # type: ignore[assignment]

    await service.on_chat_message(
        conv_id="mentor-standalone-u", content="hi",
        user=UserRef(id=2, username="bob"),
    )

    assert not [m for m in broadcasts if isinstance(m, SystemMessage)]


def test_every_offered_tool_is_mapped_or_exempt() -> None:
    """Every tool any handler can offer must have a notice or be deliberately exempt,
    so a newly added tool can't silently ship without a user-facing description."""
    handlers = build_persona_handlers()
    offered: set[str] = set()
    for handler in handlers.values():
        for schema in handler.tool_schemas():
            offered.add(schema["name"])

    missing = offered - set(TOOL_NOTICES) - NOTICE_EXEMPT_TOOLS
    assert not missing, (
        f"tools missing a TOOL_NOTICES entry (add copy or mark exempt): {sorted(missing)}"
    )


def test_notice_copy_has_no_stale_entries() -> None:
    """Every mapped/exempt tool name should still be offered by some handler."""
    handlers = build_persona_handlers()
    offered: set[str] = set()
    for handler in handlers.values():
        for schema in handler.tool_schemas():
            offered.add(schema["name"])

    stale = (set(TOOL_NOTICES) | NOTICE_EXEMPT_TOOLS) - offered
    assert not stale, f"notice copy references tools no handler offers: {sorted(stale)}"
