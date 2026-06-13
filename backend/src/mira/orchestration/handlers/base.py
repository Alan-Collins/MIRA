"""Persona-handler protocol and the per-dispatch context.

A handler owns the full turn flow for one persona kind: build the system prompt,
decide the tools, call the LLM with a streaming bridge, and handle the reply.
Handlers are stateless — everything they need comes off the
:class:`DispatchContext`, whose ``svc`` is the ChatService that holds the repos,
LLM client, connection broadcast, and shared helpers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..chat_service import ChatService


@dataclass
class DispatchContext:
    svc: "ChatService"
    conv_id: str
    history: list[dict]
    user_id: int | None


class PersonaHandler:
    """Strategy object for one persona kind. Stateless; built once at startup."""

    def tool_schemas(self) -> list[dict]:
        """The tool schemas this persona may offer (persona-static, maximal set)."""
        return []

    async def dispatch(self, ctx: DispatchContext) -> None:
        raise NotImplementedError
