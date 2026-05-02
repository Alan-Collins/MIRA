"""ConversationRepository protocol and shared dataclasses."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Message:
    role: str
    content: str
    ts: str
    hidden: bool = False


@dataclass(frozen=True)
class Session:
    conv_id: str
    kind: str
    parent_conv_id: str | None = None
    user_id: str | None = None
    created_at: str = ""
    exercise_id: int | None = None
    archived: bool = False
    archive_reason: str | None = None


@dataclass(frozen=True)
class ConversationMeta:
    conv_id: str
    title: str | None
    created_at: str
    last_message_at: str | None


class ConversationRepository(Protocol):
    async def ensure_session(self, conv_id: str, kind: str, parent_conv_id: str | None, user_id: str | None = None) -> Session: ...
    async def get_session(self, conv_id: str) -> Session | None: ...
    async def get_session_owner(self, conv_id: str) -> str | None: ...
    async def list_messages(self, conv_id: str) -> list[Message]: ...
    async def append_message(self, conv_id: str, role: str, content: str, hidden: bool = False) -> Message: ...
    async def clear_messages(self, conv_id: str) -> None: ...
    async def save_code_snapshot(self, conv_id: str, language: str, content: str) -> None: ...
    async def get_code_snapshot(self, conv_id: str) -> tuple[str, str] | None: ...
    async def set_session_exercise(self, conv_id: str, exercise_id: int) -> None: ...
    async def archive_session(self, conv_id: str, reason: str) -> None: ...
    async def get_active_sessions_for_exercise(self, exercise_id: int) -> list[Session]: ...
    async def list_conversations(self, kind: str, user_id: str) -> list[ConversationMeta]: ...
    async def set_conversation_title(self, conv_id: str, title: str) -> None: ...
    async def update_conversation_title(self, conv_id: str, title: str, user_id: str) -> bool: ...
