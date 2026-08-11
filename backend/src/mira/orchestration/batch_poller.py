"""BatchPollerService — drives submitted batch jobs to completion.

MIRA submits deferred LLM work to a provider's batch API and forgets about it;
this service is what remembers. It periodically polls every open job, and once a
batch reaches a terminal state hands the results to the handler registered for
that job's ``kind``, which writes them back into the pipeline that queued them.

The design rule throughout is **never strand work**. A job stays open until its
results are applied, so a crash mid-write-back retries rather than loses the
results; and a batch that can never produce results (failed, expired, or queued
by a pipeline that no longer exists) is closed out rather than retried forever.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

from ..llm.base import BatchNotSupportedError, BatchPoll, BatchResult

if TYPE_CHECKING:
    from ..llm.base import LLMProvider
    from ..storage.batch_repository import BatchJob, BatchJobRepository

logger = logging.getLogger(__name__)

# Terminal statuses that carry no usable results.
_FAILURE_STATUSES = ("failed", "expired", "cancelled")


class BatchResultHandler(Protocol):
    """Writes one pipeline's batch results back into MIRA."""

    async def apply(self, job: "BatchJob", results: list[BatchResult]) -> None:
        """Persist ``results``. Raising leaves the job open for a later retry."""
        ...

    async def on_failure(self, job: "BatchJob", reason: str) -> None:
        """The batch will never produce results; release any pipeline state."""
        ...


class UsageRecorder(Protocol):
    """Bills a finished batch's tokens to the students who queued the work."""

    async def __call__(self, job: "BatchJob", results: list[BatchResult]) -> None:
        ...


class BatchPollerService:
    def __init__(
        self,
        *,
        repo: "BatchJobRepository",
        provider_for: Callable[[str], "LLMProvider"],
        handlers: dict[str, BatchResultHandler],
        usage_recorder: "UsageRecorder | None" = None,
    ) -> None:
        self._repo = repo
        self._provider_for = provider_for
        self._handlers = handlers
        self._usage_recorder = usage_recorder

    async def poll_once(self) -> None:
        """Poll every open job once. Never raises — one bad job must not stop the rest."""
        for job in await self._repo.open_jobs():
            try:
                await self._poll_job(job)
            except Exception:  # noqa: BLE001 - the loop must survive any single job
                logger.exception("batch poll failed for job %s; will retry", job.batch_id)

    async def _poll_job(self, job: "BatchJob") -> None:
        # A completed-but-unapplied job is re-polled rather than cached, because
        # results only exist provider-side until we write them back.
        try:
            provider = self._provider_for(job.provider)
            poll = await provider.poll_batch(job.batch_id)
        except BatchNotSupportedError:
            # The deployment switched providers while this batch was in flight.
            # Leave it open: switching back is enough to recover the work.
            logger.warning(
                "batch job %s was submitted to %r, which cannot poll batches now; "
                "leaving it open",
                job.batch_id, job.provider,
            )
            return
        except Exception:  # noqa: BLE001 - transport failures are expected and retryable
            logger.exception("could not poll batch %s; leaving it open", job.batch_id)
            return

        if not poll.is_terminal:
            if poll.status != job.status:
                await self._repo.mark_status(job.batch_id, poll.status)
            return

        if poll.status in _FAILURE_STATUSES:
            await self._close_out_failure(
                job, f"batch ended with status {poll.status!r}", status=poll.status,
                poll=poll,
            )
            return

        handler = self._handlers.get(job.kind)
        if handler is None:
            # The queueing pipeline is gone. Nothing can consume these results,
            # so close the job instead of re-polling it on every tick forever.
            await self._close_out_failure(
                job, f"no handler registered for kind {job.kind!r}", status=poll.status,
                notify=False, poll=poll,
            )
            return

        await self._repo.mark_terminal(
            job.batch_id,
            status=poll.status,
            provider_submitted_at=poll.provider_submitted_at,
            provider_completed_at=poll.provider_completed_at,
        )
        # A raise here leaves applied_at unset, so the next tick retries.
        await handler.apply(job, poll.results)
        # Bill only now: a retried job re-applies every item, so recording usage
        # before the write-back succeeds would charge the same tokens twice.
        await self._record_usage(job, poll.results)
        await self._repo.mark_applied(job.batch_id)
        failed_items = [r for r in poll.results if not r.succeeded]
        logger.info(
            "batch job %s (%s) applied: %d item(s), %d failed",
            job.batch_id, job.kind, len(poll.results), len(failed_items),
        )

    async def _record_usage(self, job: "BatchJob", results: list[BatchResult]) -> None:
        """Best-effort billing. The results are already written back by now, so
        a failure here must not send the job round the retry loop again — that
        would re-apply work that is done. Lost tokens are logged instead."""
        if self._usage_recorder is None:
            return
        try:
            await self._usage_recorder(job, results)
        except Exception:  # noqa: BLE001 - applied results outrank a usage row
            logger.exception(
                "could not record usage for batch %s; its tokens go unbilled",
                job.batch_id,
            )

    async def _close_out_failure(
        self,
        job: "BatchJob",
        reason: str,
        *,
        status: str,
        notify: bool = True,
        poll: "BatchPoll | None" = None,
    ) -> None:
        logger.error("batch job %s (%s) cannot complete: %s", job.batch_id, job.kind, reason)
        # A failed batch's turnaround is still worth measuring — it is how long
        # the deployment waited before finding out.
        await self._repo.mark_terminal(
            job.batch_id,
            status=status,
            error=reason,
            provider_submitted_at=poll.provider_submitted_at if poll else None,
            provider_completed_at=poll.provider_completed_at if poll else None,
        )
        if notify:
            handler = self._handlers.get(job.kind)
            if handler is not None:
                await handler.on_failure(job, reason)
        await self._repo.mark_applied(job.batch_id)


async def run_periodic_batch_poll(
    *,
    poller: BatchPollerService,
    interval_seconds: int,
) -> None:
    """Poll open batch jobs forever, spawned from the server lifespan.

    Batch windows are measured in hours, so the interval is minutes, not
    seconds — polling harder does not make a batch finish sooner.
    """
    while True:
        try:
            await asyncio.sleep(interval_seconds)
            await poller.poll_once()
        except asyncio.CancelledError:
            logger.info("batch poller cancelled")
            raise
        except Exception:  # noqa: BLE001 - the loop must outlive any failure
            logger.exception("batch poll tick failed")
