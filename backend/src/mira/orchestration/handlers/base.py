"""Persona-handler protocol and the per-dispatch context.

A handler owns the full turn flow for one persona kind: build the system prompt,
decide the tools, call the LLM with a streaming bridge, and handle the reply.
Handlers are stateless — everything they need comes off the
:class:`DispatchContext`, whose ``svc`` is the ChatService that holds the repos,
LLM client, connection broadcast, and shared helpers.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ...storage.base import Message
from ...ws.protocol import ServerChatMessage, SystemMessage
from ..streaming import ReplyStream

if TYPE_CHECKING:
    from ..chat_service import ChatService


# Single source for the user-facing notice when a reply hits the output cap.
# Shared by every handler so the wording can't drift between personas.
_TOO_LONG_NOTICE = (
    "The AI response was too long and could not be processed. Please try again."
)


@dataclass
class DispatchContext:
    svc: "ChatService"
    conv_id: str
    history: list[dict]
    user_id: int | None


async def notify_too_long(svc: "ChatService", conv_id: str, stream: ReplyStream) -> None:
    """Close a half-streamed bubble and post the standard 'response too long' notice."""
    await stream.end()
    await svc._broadcast(conv_id, SystemMessage(content=_TOO_LONG_NOTICE))


async def persist_preamble(
    svc: "ChatService", conv_id: str, stream: ReplyStream, text: str
) -> None:
    """Finalize and persist a tool-use preamble as its own assistant message.

    Called when a tool-using persona streamed text ("Let me run the tests…")
    before making a tool call: keep that bubble on screen (``commit_segment``)
    and persist it so the user sees what the AI said. Blank preambles are
    ignored. The post-tool reply streams into a fresh bubble afterwards.
    """
    if not text.strip():
        return
    await stream.commit_segment()
    await svc._repo.append_message(conv_id, "assistant", text)


async def persist_tool_cycle(
    svc: "ChatService",
    conv_id: str,
    tool_use_blocks: list,
    tool_results: list,
) -> None:
    """Persist one tool round-trip as structured, hidden rows.

    The assistant ``tool_use`` blocks and the ``tool_result`` blocks are stored
    in ``content_json`` (text stays empty — any visible preamble is its own row
    via :func:`persist_preamble`). They are hidden from the UI/transcripts but
    replayed into the LLM history each turn, so the whole tool exchange stays in
    the cached prompt prefix instead of being rebuilt from scratch.
    """
    await svc._repo.append_message(
        conv_id, "assistant", "", hidden=True,
        content_json=json.dumps(tool_use_blocks),
    )
    await svc._repo.append_message(
        conv_id, "user", "", hidden=True,
        content_json=json.dumps(tool_results),
    )


async def finalize_reply(
    svc: "ChatService", conv_id: str, stream: ReplyStream, reply: str, sender: str
) -> Message:
    """Persist a plain-text assistant reply, falling back to ServerChatMessage.

    For personas whose reply is plain text: append it, and if nothing streamed
    (``stream.end`` returns False) broadcast the legacy ServerChatMessage so the
    client still renders the bubble. Returns the persisted message.
    """
    msg = await svc._repo.append_message(conv_id, "assistant", reply)
    if not await stream.end(ts=msg.ts):
        await svc._broadcast(
            conv_id,
            ServerChatMessage(conv_id=conv_id, sender=sender, content=reply),
        )
    return msg


class PersonaHandler:
    """Strategy object for one persona kind. Stateless; built once at startup."""

    def tool_schemas(self) -> list[dict]:
        """The tool schemas this persona may offer (persona-static, maximal set)."""
        return []

    async def dispatch(self, ctx: DispatchContext) -> None:
        raise NotImplementedError
