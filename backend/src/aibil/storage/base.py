"""ConversationRepository protocol and shared dataclasses."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Message:
    role: str
    content: str
    ts: str


@dataclass(frozen=True)
class Session:
    conv_id: str
    kind: str
    parent_conv_id: str | None
    created_at: str
    user_id: str | None = None


class ConversationRepository(Protocol):
    async def ensure_session(self, conv_id: str, kind: str, parent_conv_id: str | None, user_id: str | None = None) -> Session: ...
    async def get_session(self, conv_id: str) -> Session | None: ...
    async def list_messages(self, conv_id: str) -> list[Message]: ...
    async def append_message(self, conv_id: str, role: str, content: str) -> Message: ...
    async def clear_messages(self, conv_id: str) -> None: ...
    async def save_code_snapshot(self, conv_id: str, language: str, content: str) -> None: ...
    async def get_code_snapshot(self, conv_id: str) -> tuple[str, str] | None: ...
