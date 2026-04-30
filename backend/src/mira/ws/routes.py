"""``/ws`` WebSocket endpoint; delegates frames to ``WSHandler.dispatch``."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..auth.tokens import decode_access_token

router = APIRouter()
logger = logging.getLogger(__name__)


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, token: str | None = None) -> None:
    user = None if token is None else decode_access_token(token)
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
            conv_id = await handler.dispatch(ws, raw, user_id=user.username)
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
                handler._chat.maybe_run_pipeline(conv_id, user.username, summarizer)
            )
