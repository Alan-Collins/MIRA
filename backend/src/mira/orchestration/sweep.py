"""Backstop sweep: re-fire summarisation for sessions the live triggers missed.

The in-process triggers (``ChatService.on_chat_message`` + WS-disconnect +
explicit End/Archive) cover the common path, but they can miss work if:

- the server restarted between turns
- an exception cancelled the task before it claimed the in-flight lock
- a long-idle session never explicitly ended

This sweep periodically lists sessions whose ``last_summarized_message_id``
trails their newest message id and dispatches ``maybe_run_pipeline`` for
each. ``maybe_run_pipeline`` is itself idempotent under the watermark model,
so being too eager is safe — it just no-ops.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol

from ..storage.retention import purge_expired_conversation_data

if TYPE_CHECKING:
    from .chat_service import ChatService
    from ..storage.base import ConversationRepository
    from ..storage.config_repository import ConfigRepository
    from ..summarization.summarizer import Summarizer
    from ..ws.connection_manager import ConnectionManager

logger = logging.getLogger(__name__)


class _SweepableRepo(Protocol):
    async def list_sessions_with_unsummarised_messages(
        self, limit: int = 50, *, exclude_conv_ids: Sequence[str] | None = None
    ) -> list[tuple[str, str | None]]: ...


async def sweep_unsummarised_sessions(
    *,
    repo: "_SweepableRepo | ConversationRepository",
    chat_service: "ChatService",
    summarizer: "Summarizer",
    limit: int = 50,
    conn_manager: "ConnectionManager | None" = None,
    disconnect_grace_seconds: float = 30.0,
) -> int:
    """Run one sweep pass. Returns the count of sessions actually summarised.

    The count is what ``maybe_run_pipeline`` reports, not the number of times it
    was called: a session it declines is not a dispatch, and counting the call
    made an idle sweep log as though it had done work every interval.

    The sweep is the single trigger for socket-drop summarisation (the live WS
    path no longer fires the pipeline on disconnect). To avoid summarising a
    session that is merely mid-conversation, it consults ``conn_manager``:

    - currently connected → skip (the student is still here),
    - disconnected for less than ``disconnect_grace_seconds`` → skip this pass
      (a transient drop/HMR/tab-switch may reconnect; the next pass catches a
      real leave),
    - disconnected longer than the grace, or no live socket and no recent
      disconnect record (e.g. a session predating a server restart) → dispatch.

    Connected sessions are excluded in the *query* rather than skipped here, so
    they cannot consume slots in a capped candidate window and starve a finished
    session out of the sweep entirely. The `is_connected` check below is kept as
    the race guard: a student can reconnect between the query and the dispatch.

    With ``conn_manager=None`` every lagging session is dispatched (legacy
    behaviour, used where connection state is irrelevant).
    """
    rows = await repo.list_sessions_with_unsummarised_messages(
        limit=limit,
        exclude_conv_ids=conn_manager.active_conv_ids() if conn_manager else None,
    )
    dispatched = 0
    for conv_id, user_id in rows:
        if not user_id:
            # Sessions without a user_id can't be attributed; skip them.
            continue
        if conn_manager is not None:
            if conn_manager.is_connected(conv_id):
                continue
            age = conn_manager.disconnected_since(conv_id)
            if age is not None and age < disconnect_grace_seconds:
                continue
        try:
            if await chat_service.maybe_run_pipeline(conv_id, user_id, summarizer):
                dispatched += 1
        except Exception:
            logger.exception(
                "backstop sweep: maybe_run_pipeline raised for conv_id=%s", conv_id,
            )
    return dispatched


async def run_retention_purge(
    *,
    repo: "ConversationRepository",
    config_repo: "ConfigRepository",
) -> int:
    """Read the configured retention window and purge expired data once.

    No-op (returns 0) when ``retention_days`` is unset/empty/<=0. Errors are
    swallowed by the caller so a purge failure can't kill the sweep loop.
    """
    retention_days = await config_repo.get("retention_days")
    return await purge_expired_conversation_data(repo._conn, retention_days)


async def run_periodic_sweep(
    *,
    repo: "_SweepableRepo | ConversationRepository",
    chat_service: "ChatService",
    summarizer: "Summarizer",
    interval_seconds: float,
    limit: int = 50,
    config_repo: "ConfigRepository | None" = None,
    conn_manager: "ConnectionManager | None" = None,
    disconnect_grace_seconds: float = 30.0,
) -> None:
    """Long-running coroutine: sweep every ``interval_seconds``.

    Each pass re-fires missed summarisation and, when ``config_repo`` is
    provided and a retention window is configured, purges expired
    conversation-level data. Cancellation-friendly: catches
    ``asyncio.CancelledError`` to allow clean shutdown from the FastAPI lifespan.
    """
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            dispatched = await sweep_unsummarised_sessions(
                repo=repo,
                chat_service=chat_service,
                summarizer=summarizer,
                limit=limit,
                conn_manager=conn_manager,
                disconnect_grace_seconds=disconnect_grace_seconds,
            )
            if dispatched:
                logger.info("backstop sweep dispatched %d session(s)", dispatched)
            if config_repo is not None:
                try:
                    purged = await run_retention_purge(repo=repo, config_repo=config_repo)
                    if purged:
                        logger.info("retention purge removed %d session(s)", purged)
                except Exception:
                    logger.exception("retention purge failed; continuing")
        except asyncio.CancelledError:
            logger.info("backstop sweep cancelled")
            raise
        except Exception:
            logger.exception("backstop sweep iteration failed; continuing")
