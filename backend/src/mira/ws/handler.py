"""Per-frame dispatch: join, chat_message, chat_cleared."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..orchestration.chat_service import ChatService
from ..personas.registry import kind_for_conv_id
from .connection_manager import ConnectionManager
from .protocol import (
    CLIENT_MESSAGE,
    ArchiveSession,
    ChatCleared,
    ClientChatMessage,
    EndSession,
    JoinMessage,
    RunCodeRequest,
    SystemMessage,
)

logger = logging.getLogger(__name__)


class WSHandler:
    def __init__(
        self,
        *,
        chat_service: ChatService,
        conn_manager: ConnectionManager,
    ) -> None:
        self._chat = chat_service
        self._conns = conn_manager

    async def dispatch(
        self,
        ws: Any,
        raw: dict[str, Any],
        user_id: str | None = None,
        numeric_user_id: int | None = None,
    ) -> str | None:
        """Route one incoming frame. Returns the conv_id the socket joined, if any."""
        msg = CLIENT_MESSAGE.validate_python(raw)

        if isinstance(msg, JoinMessage):
            self._conns.register(msg.conv_id, ws)
            await self._chat.on_join(
                conv_id=msg.conv_id,
                is_popup=msg.is_popup,
                parent_conv_id=msg.parent_conv_id,
                user_id=user_id,
                ws=ws,
                exercise_id=msg.exercise_id,
                topic_index=msg.topic_index,
                mode=msg.mode,
            )
            return msg.conv_id

        if isinstance(msg, ClientChatMessage):
            await self._chat.on_chat_message(
                conv_id=msg.conv_id,
                content=msg.content,
                user_id=user_id,
                numeric_user_id=numeric_user_id,
            )
            return None

        if isinstance(msg, ChatCleared):
            await self._chat.on_chat_cleared(conv_id=msg.conv_id, user_id=user_id)
            return None

        if isinstance(msg, RunCodeRequest):
            if kind_for_conv_id(msg.conv_id) != "pair_coder":
                await ws.send_json(
                    SystemMessage(content="Code execution is not available in this session type.").model_dump()
                )
                return None
            # TODO: also reject navigator-mode pair_coder sessions (requires DB lookup for mode field;
            # deferred until Docker sandboxing in Issue 4b/4c makes misfired runs safe)
            await self._chat.on_run_code(
                conv_id=msg.conv_id,
                language=msg.code.language,
                content=msg.code.content,
                args=msg.code.args,
                user_id=user_id,
            )
            return None

        if isinstance(msg, ArchiveSession):
            await self._chat.on_archive_session(msg.conv_id, msg.reason, user_id=user_id)
            return None

        if isinstance(msg, EndSession):
            summarizer = ws.app.state.summarizer
            asyncio.create_task(
                self._chat.maybe_run_pipeline(msg.conv_id, user_id, summarizer)
            )
            return None

        logger.warning("unexpected client message type: %r", msg)
        return None
