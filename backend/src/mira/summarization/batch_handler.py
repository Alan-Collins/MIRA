"""Writes deferred session-summary results back into MIRA.

Registered with ``BatchPollerService`` under the ``session_summary`` kind. Its
job is the tail of ``ChatService.maybe_run_pipeline``: finish each extraction,
then advance the session's watermark and pipeline status exactly as the live
path does — a batched session must end up indistinguishable from a live one.

Per-item isolation is the rule here: one session's malformed model output must
not cost the other sessions in the same batch their summaries.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..llm.base import BatchResult
    from ..storage.base import ConversationRepository
    from ..storage.batch_repository import BatchJob
    from .summarizer import Summarizer

logger = logging.getLogger(__name__)

SESSION_SUMMARY_KIND = "session_summary"


class SessionSummaryBatchHandler:
    """Applies ``session_summary`` batch results."""

    kind = SESSION_SUMMARY_KIND

    def __init__(self, *, summarizer: "Summarizer", repo: "ConversationRepository") -> None:
        self._summarizer = summarizer
        self._repo = repo

    async def apply(self, job: "BatchJob", results: list["BatchResult"]) -> None:
        for result in results:
            payload = job.payload.get(result.custom_id)
            if payload is None:
                logger.error(
                    "batch %s returned unknown custom_id %r; nothing to apply",
                    job.batch_id, result.custom_id,
                )
                continue
            conv_id = payload.get("call", {}).get("conv_id") or result.custom_id
            try:
                await self._apply_one(payload, result, conv_id)
            except Exception:  # noqa: BLE001 - one bad session must not sink the batch
                logger.exception(
                    "failed to apply batched summary for %s (batch %s)", conv_id, job.batch_id
                )
                await self._repo.set_pipeline_status(conv_id, "failed")

    async def _apply_one(self, payload: dict, result: "BatchResult", conv_id: str) -> None:
        if not result.succeeded:
            # The item failed provider-side. Leave the watermark unadvanced so
            # the backstop sweep re-queues this session later.
            logger.warning(
                "batched summary item for %s failed: %s", conv_id, result.error
            )
            await self._repo.set_pipeline_status(conv_id, "failed")
            return

        raw_output = "".join(
            block.get("text", "")
            for block in result.response.content
            if block.get("type") == "text"
        )
        await self._summarizer.apply_batch_result(payload, raw_output)
        # Only now is the session genuinely summarised: advancing the watermark
        # earlier would let a failed write-back look like completed work.
        max_message_id = payload.get("max_message_id")
        if max_message_id is not None:
            await self._repo.set_last_summarized_message_id(conv_id, max_message_id)
        await self._repo.set_pipeline_status(conv_id, "complete")
        logger.info("applied batched summary for %s", conv_id)

    async def on_failure(self, job: "BatchJob", reason: str) -> None:
        """The whole batch died. Park every session it covered.

        The watermark stays where it was, so nothing is lost — but the session is
        parked rather than released back to the sweep. A batch that expires or is
        rejected will do so again on resubmission, and an automatic re-queue of a
        provider-side failure is the loop that has no exit: submit, expire,
        submit. A manager retries it once the provider is known to be healthy.
        """
        for payload in job.payload.values():
            conv_id = payload.get("call", {}).get("conv_id")
            if conv_id:
                await self._repo.record_pipeline_failure(
                    conv_id, f"batch {job.batch_id}: {reason}"
                )
        logger.error(
            "session-summary batch %s failed (%s); %d session(s) parked",
            job.batch_id, reason, len(job.payload),
        )
