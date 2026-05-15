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
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from .chat_service import ChatService
    from ..storage.base import ConversationRepository
    from ..summarization.summarizer import Summarizer

logger = logging.getLogger(__name__)


class _SweepableRepo(Protocol):
    async def list_sessions_with_unsummarised_messages(
        self, limit: int = 50
    ) -> list[tuple[str, str | None]]: ...


async def sweep_unsummarised_sessions(
    *,
    repo: "_SweepableRepo | ConversationRepository",
    chat_service: "ChatService",
    summarizer: "Summarizer",
    limit: int = 50,
) -> int:
    """Run one sweep pass. Returns the count of sessions dispatched."""
    rows = await repo.list_sessions_with_unsummarised_messages(limit=limit)
    dispatched = 0
    for conv_id, user_id in rows:
        if not user_id:
            # Sessions without a user_id can't be attributed; skip them.
            continue
        try:
            await chat_service.maybe_run_pipeline(conv_id, user_id, summarizer)
            dispatched += 1
        except Exception:
            logger.exception(
                "backstop sweep: maybe_run_pipeline raised for conv_id=%s", conv_id,
            )
    return dispatched


async def run_periodic_sweep(
    *,
    repo: "_SweepableRepo | ConversationRepository",
    chat_service: "ChatService",
    summarizer: "Summarizer",
    interval_seconds: float,
    limit: int = 50,
) -> None:
    """Long-running coroutine: sweep every ``interval_seconds``.

    Cancellation-friendly: catches ``asyncio.CancelledError`` to allow clean
    shutdown from the FastAPI lifespan.
    """
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            dispatched = await sweep_unsummarised_sessions(
                repo=repo,
                chat_service=chat_service,
                summarizer=summarizer,
                limit=limit,
            )
            if dispatched:
                logger.info("backstop sweep dispatched %d session(s)", dispatched)
        except asyncio.CancelledError:
            logger.info("backstop sweep cancelled")
            raise
        except Exception:
            logger.exception("backstop sweep iteration failed; continuing")
