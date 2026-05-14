"""``/ws`` WebSocket endpoint; delegates frames to ``WSHandler.dispatch``."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..auth.tokens import decode_access_token
from ..config import get_settings
from ..ws import rate_limiter
from ..ws.protocol import RateLimitedMessage

router = APIRouter()
logger = logging.getLogger(__name__)

MIN_INTERVAL_DEFAULT = 3.0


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
            raw = await ws.receive_json()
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
            conv_id = await handler.dispatch(ws, raw, user_id=user.username, numeric_user_id=user.id)
            if conv_id is not None:
                joined.add(conv_id)
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("unhandled error on /ws")
    finally:
        for conv_id in joined:
            conns.unregister(conv_id, ws)
        summarizer = ws.app.state.summarizer
        for conv_id in joined:
            asyncio.create_task(
                handler._chat.maybe_run_pipeline(
                    conv_id, user.username, summarizer,
                    numeric_user_id=user.id,
                )
            )
