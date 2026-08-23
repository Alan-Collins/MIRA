"""Per-frame dispatch: join, chat_message, chat_cleared."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from ..orchestration.chat_service import ChatService

if TYPE_CHECKING:
    from ..auth.models import UserRef
from ..tasks import spawn
from ..personas.registry import kind_for_conv_id
from .connection_manager import ConnectionManager
from .protocol import (
    CLIENT_MESSAGE,
    ArchiveSession,
    ChatCleared,
    ClientChatMessage,
    EndSession,
    JoinMessage,
    AidevRevealRequest,
    AidevSubmitRequest,
    PredictRunNextRequest,
    RunCodeRequest,
    SystemMessage,
)

logger = logging.getLogger(__name__)

_TOO_LONG_MESSAGES: dict[tuple[str, str], str] = {
    ("chat_message", "content"): "Message too long (maximum 2,000 characters for chat).",
    ("chat_message", "code"): (
        "Code too long to share (maximum 3,000 characters). "
        "Trim the editor, or ask about one part of it."
    ),
    ("chat_message", "terminal_output"): "Terminal output too long (maximum 8,000 characters).",
    ("run_code", "content"): "Code too long (maximum 32,000 characters).",
    ("run_code", "args"): "Args too long (maximum 500 characters).",
}


def _friendly_validation_error(raw: dict, exc: "ValidationError") -> str:
    msg_type = raw.get("type", "") if isinstance(raw, dict) else ""
    for err in exc.errors():
        if err.get("type") == "string_too_long":
            field = err.get("loc", ("",))[-1]
            key = (str(msg_type), str(field))
            if key in _TOO_LONG_MESSAGES:
                return _TOO_LONG_MESSAGES[key]
    return "Invalid message."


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
        user: "UserRef | None" = None,
    ) -> str | None:
        """Route one incoming frame. Returns the conv_id the socket joined, if any."""
        try:
            msg = CLIENT_MESSAGE.validate_python(raw)
        except ValidationError as exc:
            friendly = _friendly_validation_error(raw, exc)
            await ws.send_json(SystemMessage(content=friendly).model_dump())
            return None

        if isinstance(msg, JoinMessage):
            joined = await self._chat.on_join(
                conv_id=msg.conv_id,
                is_popup=msg.is_popup,
                parent_conv_id=msg.parent_conv_id,
                user=user,
                ws=ws,
                exercise_id=msg.exercise_id,
                topic_uid=msg.topic_uid,
                topic_index=msg.topic_index,
                mode=msg.mode,
                parent_code=msg.parent_code,
                parent_code_language=msg.parent_code_language,
            )
            if not joined:
                await ws.send_json(
                    SystemMessage(content="You do not have access to this conversation.").model_dump()
                )
                return None
            # Register only after the ownership check passes so non-owners
            # never receive live broadcasts for the conversation.
            self._conns.register(msg.conv_id, ws)
            return msg.conv_id

        if isinstance(msg, ClientChatMessage):
            await self._chat.on_chat_message(
                conv_id=msg.conv_id,
                content=msg.content,
                code=msg.code,
                code_language=msg.code_language,
                terminal_output=msg.terminal_output,
                user=user,
            )
            return None

        if isinstance(msg, ChatCleared):
            summarizer = ws.app.state.summarizer
            spawn(
                self._chat.maybe_run_pipeline(
                    msg.conv_id, user.id if user else None, summarizer,
                )
            )
            await self._chat.on_chat_cleared(conv_id=msg.conv_id, user=user)
            return None

        if isinstance(msg, RunCodeRequest):
            if kind_for_conv_id(msg.conv_id) not in (
                "pair_coder", "broken_code", "predict_run", "playground", "ai_assisted_dev"
            ):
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
                image_slug=msg.code.image_slug,
                before_script=msg.code.before_script,
                mem_limit_mb=msg.code.mem_limit_mb,
                timeout_s=msg.code.timeout_s,
                user=user,
            )
            return None

        if isinstance(msg, PredictRunNextRequest):
            if kind_for_conv_id(msg.conv_id) != "predict_run":
                await ws.send_json(
                    SystemMessage(content="This session type has no snippets to advance.").model_dump()
                )
                return None
            await self._chat.on_predict_run_next(msg.conv_id, user=user)
            return None

        if isinstance(msg, (AidevSubmitRequest, AidevRevealRequest)):
            if kind_for_conv_id(msg.conv_id) != "ai_assisted_dev":
                await ws.send_json(
                    SystemMessage(
                        content="This session type has no checks to submit."
                    ).model_dump()
                )
                return None
            if isinstance(msg, AidevSubmitRequest):
                await self._chat.on_aidev_submit(conv_id=msg.conv_id, user=user)
            else:
                await self._chat.on_aidev_reveal(
                    conv_id=msg.conv_id, target=msg.target, user=user
                )
            return None

        if isinstance(msg, ArchiveSession):
            summarizer = ws.app.state.summarizer
            spawn(
                self._chat.maybe_run_pipeline(
                    msg.conv_id, user.id if user else None, summarizer,
                )
            )
            await self._chat.on_archive_session(msg.conv_id, user=user)
            return None

        if isinstance(msg, EndSession):
            summarizer = ws.app.state.summarizer
            spawn(
                self._chat.maybe_run_pipeline(
                    msg.conv_id, user.id if user else None, summarizer,
                )
            )
            await self._chat.on_end_session(
                msg.conv_id, user=user, status=msg.status
            )
            return None

        logger.warning("unexpected client message type: %r", msg)
        return None
