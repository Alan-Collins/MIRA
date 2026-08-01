"""The provider-agnostic batch contract in ``llm/base.py``.

Batch is an *optional* provider capability: a provider opts in by setting
``SUPPORTS_BATCH`` and implementing ``submit_batch`` / ``poll_batch``. The base
class must make the unsupported case explicit (rather than silently returning
nothing), because a call site that thinks it queued work and did not would leave
a session unsummarised forever.
"""

from __future__ import annotations

import pytest

from mira.llm.base import (
    BatchNotSupportedError,
    BatchPoll,
    BatchRequestItem,
    BatchResult,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMUsage,
)


class _Minimal(LLMProvider):
    """A provider that implements only the single-turn contract."""

    name = "minimal"
    display_name = "Minimal"
    default_model = "m-1"

    @classmethod
    def is_configured(cls) -> bool:
        return True

    @classmethod
    def create(cls) -> LLMProvider:
        return cls()

    async def generate(self, request, *, on_delta=None):
        raise NotImplementedError


def _request() -> LLMRequest:
    return LLMRequest(model="m-1", max_tokens=10, messages=[], system="s")


def test_batch_unsupported_by_default():
    assert _Minimal.SUPPORTS_BATCH is False


async def test_submit_batch_raises_when_unsupported():
    prov = _Minimal()
    with pytest.raises(BatchNotSupportedError):
        await prov.submit_batch([BatchRequestItem(custom_id="a", request=_request())])


async def test_poll_batch_raises_when_unsupported():
    prov = _Minimal()
    with pytest.raises(BatchNotSupportedError):
        await prov.poll_batch("batch-1")


def test_batch_poll_terminal_states():
    """The poller drives off these; getting them wrong strands jobs."""
    assert BatchPoll(status="completed", results=[]).is_terminal is True
    assert BatchPoll(status="failed", results=[]).is_terminal is True
    assert BatchPoll(status="expired", results=[]).is_terminal is True
    assert BatchPoll(status="in_progress", results=[]).is_terminal is False
    assert BatchPoll(status="validating", results=[]).is_terminal is False


def test_batch_result_carries_response_or_error():
    ok = BatchResult(
        custom_id="a",
        response=LLMResponse(
            content=[{"type": "text", "text": "hi"}],
            stop_reason="end_turn",
            usage=LLMUsage(input_tokens=1, output_tokens=1),
            model="m-1",
        ),
    )
    assert ok.succeeded is True
    assert BatchResult(custom_id="b", error="rate_limited").succeeded is False
