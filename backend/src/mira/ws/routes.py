"""``/ws`` WebSocket endpoint; delegates frames to ``WSHandler.dispatch``."""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..auth.models import UserRef
from ..auth.ws_tickets import consume_ticket
from ..config import get_settings
from ..llm.base import LLMProviderError
from ..ws import rate_limiter
from ..ws.protocol import RateLimitedMessage, SystemMessage

router = APIRouter()
logger = logging.getLogger(__name__)

MIN_INTERVAL_DEFAULT = 3.0

# Runs get their own, much shorter floor. It is not metering an LLM turn — it
# exists so one looping client cannot monopolise the runner's concurrency slots,
# which bound how many containers run at once but not how often one client asks.
# A second is far below a human's click cadence (the Run button is disabled for
# the duration of a run anyway) and far above what a script would want.
RUN_INTERVAL_DEFAULT = 1.0

_LLM_ERROR_NOTICE = (
    "The assistant is temporarily unavailable. Your message was saved — "
    "please try again in a moment."
)
_GENERIC_ERROR_NOTICE = "Something went wrong handling that message. Please try again."


async def _get_interval(app: object, key: str, default: float) -> float:
    try:
        config_repo = app.state.config_repo  # type: ignore[attr-defined]
        val = await config_repo.get(key)
        if val is not None:
            return float(val)
    except Exception:
        pass
    return default


async def _get_min_interval(app: object) -> float:
    return await _get_interval(app, "ws_min_message_interval", MIN_INTERVAL_DEFAULT)


async def _get_run_interval(app: object) -> float:
    return await _get_interval(app, "ws_min_run_interval", RUN_INTERVAL_DEFAULT)


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, ticket: str | None = None) -> None:
    # Origin validation — must run before ws.accept().
    settings = get_settings()
    origin = ws.headers.get("origin")
    if origin not in settings.allowed_origins_set:
        await ws.close(code=4003)
        return

    # Auth is by single-use ticket (Issue 14), not a JWT in the URL. The ticket
    # was minted from an authenticated POST /auth/ws-ticket and is consumed here.
    user = None if ticket is None else consume_ticket(ticket)
    if user is None:
        await ws.close(code=4001)
        return
    await ws.accept()
    user_ref = UserRef.from_user(user)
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
            # Retries bypass the inter-message rate limiter: throttling a retry would
            # surface a no-Retry warning, forcing a fresh send and leaving the student
            # unsure whether the failed message went through. Resend-spam is instead
            # gated client-side by a 5s cooldown on the Retry button.
            is_retry = bool(raw.get("is_retry")) if isinstance(raw, dict) else False
            # Chat and run are throttled against separate budgets: one meters LLM
            # turns, the other sandbox containers, and a run is never sent to the
            # persona. Sharing a timer made a run consume the conversation's
            # allowance and report itself as a message.
            if msg_type in ("chat_message", "run_code") and not is_retry:
                is_run = msg_type == "run_code"
                interval = await (
                    _get_run_interval(ws.app) if is_run else _get_min_interval(ws.app)
                )
                allowed, retry_after = rate_limiter.check_and_update(
                    user.id, interval, rate_limiter.RUN if is_run else rate_limiter.CHAT
                )
                if not allowed:
                    await ws.send_text(
                        RateLimitedMessage(
                            reason="too_fast_run" if is_run else "too_fast",
                            retry_after_seconds=retry_after,
                        ).model_dump_json()
                    )
                    continue
            conv_id_raw = raw.get("conv_id") if isinstance(raw, dict) else None
            if (
                isinstance(conv_id_raw, str)
                and (conv_id_raw.startswith("manager-assistant") or conv_id_raw.startswith("playground"))
                and user.role != "manager"
            ):
                await ws.close(code=4003)
                return
            # Per-frame error isolation: a transient LLM/API failure (or any
            # bug in one frame's handling) must not tear down the socket.
            try:
                conv_id = await handler.dispatch(ws, raw, user=user_ref)
            except WebSocketDisconnect:
                raise
            except LLMProviderError:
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
        # Summarisation is NOT fired here. A raw socket drop is often transient
        # (HMR, network blip, tab backgrounding) and firing the pipeline on
        # every disconnect summarises mid-session. The connection-aware backstop
        # sweep handles real leaves: it waits out a disconnect grace and skips
        # any conv that reconnects. Deliberate ends (EndSession / ArchiveSession
        # / ChatCleared) still trigger immediately in the frame handler.
