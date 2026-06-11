"""``/ws`` WebSocket endpoint; delegates frames to ``WSHandler.dispatch``."""

from __future__ import annotations

import json
import logging

from anthropic import APIError
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..auth.tokens import decode_access_token
from ..config import get_settings
from ..tasks import spawn
from ..ws import rate_limiter
from ..ws.protocol import RateLimitedMessage, SystemMessage

router = APIRouter()
logger = logging.getLogger(__name__)

MIN_INTERVAL_DEFAULT = 3.0

_LLM_ERROR_NOTICE = (
    "The assistant is temporarily unavailable. Your message was saved — "
    "please try again in a moment."
)
_GENERIC_ERROR_NOTICE = "Something went wrong handling that message. Please try again."


async def _get_min_interval(app: object) -> float:
    try:
        config_repo = app.state.config_repo  # type: ignore[attr-defined]
        val = await config_repo.get("ws_min_message_interval")
        if val is not None:
            return float(val)
    except Exception:
        pass
    return MIN_INTERVAL_DEFAULT


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, token: str | None = None) -> None:
    # Origin validation — must run before ws.accept().
    # Preserved verbatim for Issue 14 (ticket-based auth refactor).
    settings = get_settings()
    origin = ws.headers.get("origin")
    if origin not in settings.allowed_origins_set:
        await ws.close(code=4003)
        return

    user = None if token is None else await decode_access_token(token, ws.app.state.user_repo)
    if user is None:
        await ws.close(code=4001)
        return
    await ws.accept()
    handler = ws.app.state.ws_handler
    conns = ws.app.state.conn_manager

    joined: set[str] = set()
    try:
        while True:
            try:
                raw = await ws.receive_json()
            except json.JSONDecodeError:
                await ws.send_json(SystemMessage(content="Invalid message.").model_dump())
                continue
            msg_type = raw.get("type") if isinstance(raw, dict) else None
            if msg_type in ("chat_message", "run_code"):
                min_interval = await _get_min_interval(ws.app)
                allowed, retry_after = rate_limiter.check_and_update(user.id, min_interval)
                if not allowed:
                    await ws.send_text(
                        RateLimitedMessage(
                            reason="too_fast",
                            retry_after_seconds=retry_after,
                        ).model_dump_json()
                    )
                    continue
            conv_id_raw = raw.get("conv_id") if isinstance(raw, dict) else None
            if isinstance(conv_id_raw, str) and conv_id_raw.startswith("manager-assistant") and user.role != "manager":
                await ws.close(code=4003)
                return
            # Per-frame error isolation: a transient LLM/API failure (or any
            # bug in one frame's handling) must not tear down the socket.
            try:
                conv_id = await handler.dispatch(ws, raw, user_id=user.username, numeric_user_id=user.id)
            except WebSocketDisconnect:
                raise
            except APIError:
                logger.exception("LLM call failed while handling a /ws frame")
                await ws.send_json(SystemMessage(content=_LLM_ERROR_NOTICE).model_dump())
                continue
            except Exception:
                logger.exception("unhandled error while handling a /ws frame")
                await ws.send_json(SystemMessage(content=_GENERIC_ERROR_NOTICE).model_dump())
                continue
            if conv_id is not None:
                joined.add(conv_id)
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("unhandled error on /ws")
    finally:
        for conv_id in joined:
            conns.unregister(conv_id, ws)
            if not conns.connections(conv_id):
                # Last socket gone: drop the conversation's in-memory context
                # (repopulated on the next join).
                handler._chat.clear_session_state(conv_id)
        summarizer = ws.app.state.summarizer
        for conv_id in joined:
            spawn(
                handler._chat.maybe_run_pipeline(
                    conv_id, user.username, summarizer,
                    numeric_user_id=user.id,
                )
            )
