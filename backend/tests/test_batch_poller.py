"""BatchPollerService — drives submitted batches to completion and applies results.

The poller is the only thing standing between a submitted batch and the work it
represents, so the tests focus on the ways a job could be silently stranded:
results arriving but never written back, a failed batch left open forever, or a
handler error losing the results.
"""

from __future__ import annotations

import pathlib

import aiosqlite
import pytest

from mira.llm.base import (
    BatchNotSupportedError,
    BatchPoll,
    BatchResult,
    LLMResponse,
    LLMUsage,
)
from mira.orchestration.batch_poller import BatchPollerService
from mira.storage.batch_repository import BatchJobRepository

SCHEMA = pathlib.Path(__file__).resolve().parents[1] / "src/mira/storage/schema.sql"


def _response(text="ok") -> LLMResponse:
    return LLMResponse(
        content=[{"type": "text", "text": text}],
        stop_reason="end_turn",
        usage=LLMUsage(input_tokens=1, output_tokens=1),
        model="gpt-test",
    )


class _FakeProvider:
    name = "openai_responses"
    SUPPORTS_BATCH = True

    def __init__(self, polls=None) -> None:
        self.polls = list(polls or [])
        self.polled: list[str] = []

    async def poll_batch(self, batch_id):
        self.polled.append(batch_id)
        return self.polls.pop(0) if self.polls else BatchPoll(status="in_progress", results=[])


class _NoBatchProvider:
    name = "anthropic"
    SUPPORTS_BATCH = False

    async def poll_batch(self, batch_id):
        raise BatchNotSupportedError("nope")


class _RecordingHandler:
    kind = "session_summary"

    def __init__(self, *, raises=False) -> None:
        self.applied: list[tuple[str, list[BatchResult]]] = []
        self.failures: list[str] = []
        self.raises = raises

    async def apply(self, job, results):
        if self.raises:
            raise RuntimeError("write-back exploded")
        self.applied.append((job.batch_id, results))

    async def on_failure(self, job, reason):
        self.failures.append(job.batch_id)


@pytest.fixture
async def repo(tmp_path):
    conn = await aiosqlite.connect(tmp_path / "test.db")
    sql = SCHEMA.read_text()
    await conn.executescript(sql[sql.index("CREATE TABLE IF NOT EXISTS llm_batch_jobs"):])
    yield BatchJobRepository(conn)
    await conn.close()


def _poller(repo, provider, handler):
    return BatchPollerService(
        repo=repo,
        provider_for=lambda name: provider,
        handlers={handler.kind: handler},
    )


async def _submit(repo, batch_id="b-1", kind="session_summary"):
    await repo.create(
        batch_id=batch_id, provider="openai_responses", kind=kind,
        payload={"a": {"conv_id": "office_hours-1"}}, item_count=1,
    )


# ---------------------------------------------------------------------------


async def test_in_progress_job_is_not_applied(repo):
    await _submit(repo)
    handler = _RecordingHandler()
    provider = _FakeProvider([BatchPoll(status="in_progress", results=[])])
    await _poller(repo, provider, handler).poll_once()

    assert handler.applied == []
    job = await repo.get("b-1")
    assert job.status == "in_progress"
    assert job.applied_at is None


async def test_completed_job_applies_results_then_closes(repo):
    await _submit(repo)
    handler = _RecordingHandler()
    results = [BatchResult(custom_id="a", response=_response("summary text"))]
    provider = _FakeProvider([BatchPoll(status="completed", results=results)])
    await _poller(repo, provider, handler).poll_once()

    assert len(handler.applied) == 1
    batch_id, applied = handler.applied[0]
    assert batch_id == "b-1"
    assert applied[0].response.content == [{"type": "text", "text": "summary text"}]
    job = await repo.get("b-1")
    assert job.status == "applied"
    assert job.applied_at is not None
    assert job.completed_at is not None


async def test_applied_job_is_not_polled_again(repo):
    await _submit(repo)
    handler = _RecordingHandler()
    provider = _FakeProvider([BatchPoll(status="completed", results=[])])
    poller = _poller(repo, provider, handler)
    await poller.poll_once()
    await poller.poll_once()
    assert provider.polled == ["b-1"]


async def test_handler_error_leaves_the_job_open_for_retry(repo):
    """Losing results because a write-back failed would be unrecoverable — the
    provider does not keep them indefinitely, but a retry is still the best shot."""
    await _submit(repo)
    handler = _RecordingHandler(raises=True)
    provider = _FakeProvider([BatchPoll(status="completed", results=[])])
    await _poller(repo, provider, handler).poll_once()

    job = await repo.get("b-1")
    assert job.applied_at is None
    assert job.status != "applied"


async def test_failed_batch_notifies_handler_and_closes(repo):
    """A failed batch will never produce results; leaving it open would make the
    poller retry it forever."""
    await _submit(repo)
    handler = _RecordingHandler()
    provider = _FakeProvider([BatchPoll(status="failed", results=[])])
    await _poller(repo, provider, handler).poll_once()

    assert handler.failures == ["b-1"]
    job = await repo.get("b-1")
    assert job.status == "applied"
    assert job.error


async def test_expired_batch_is_treated_as_failure(repo):
    await _submit(repo)
    handler = _RecordingHandler()
    provider = _FakeProvider([BatchPoll(status="expired", results=[])])
    await _poller(repo, provider, handler).poll_once()
    assert handler.failures == ["b-1"]
    assert (await repo.get("b-1")).status == "applied"


async def test_unknown_kind_does_not_strand_other_jobs(repo):
    await _submit(repo, batch_id="known", kind="session_summary")
    await _submit(repo, batch_id="orphan", kind="retired_pipeline")
    handler = _RecordingHandler()
    provider = _FakeProvider([
        BatchPoll(status="completed", results=[]),
        BatchPoll(status="completed", results=[]),
    ])
    await _poller(repo, provider, handler).poll_once()

    assert [b for b, _ in handler.applied] == ["known"]
    # The orphan is closed out rather than retried forever against a handler
    # that no longer exists.
    assert (await repo.get("orphan")).status == "applied"


async def test_provider_error_leaves_the_job_open(repo):
    await _submit(repo)
    handler = _RecordingHandler()

    class _Boom(_FakeProvider):
        async def poll_batch(self, batch_id):
            raise RuntimeError("network down")

    await _poller(repo, _Boom(), handler).poll_once()
    job = await repo.get("b-1")
    assert job.applied_at is None
    assert job.status == "submitted"


async def test_provider_that_cannot_batch_leaves_the_job_open(repo):
    """A provider switch mid-flight must not discard in-flight work."""
    await _submit(repo)
    handler = _RecordingHandler()
    await _poller(repo, _NoBatchProvider(), handler).poll_once()
    assert (await repo.get("b-1")).applied_at is None


async def test_poll_once_processes_every_open_job(repo):
    await _submit(repo, batch_id="b-1")
    await _submit(repo, batch_id="b-2")
    handler = _RecordingHandler()
    provider = _FakeProvider([
        BatchPoll(status="completed", results=[]),
        BatchPoll(status="completed", results=[]),
    ])
    await _poller(repo, provider, handler).poll_once()
    assert sorted(provider.polled) == ["b-1", "b-2"]


# ---------------------------------------------------------------------------
# Usage attribution
# ---------------------------------------------------------------------------


class _RecordingUsage:
    def __init__(self, *, raises=False) -> None:
        self.calls: list[tuple[str, list]] = []
        self.raises = raises

    async def __call__(self, job, results):
        if self.raises:
            raise RuntimeError("usage write failed")
        self.calls.append((job.batch_id, results))


def _poller_with_usage(repo, provider, handler, usage):
    return BatchPollerService(
        repo=repo,
        provider_for=lambda name: provider,
        handlers={handler.kind: handler},
        usage_recorder=usage,
    )


async def test_completed_batch_records_its_usage(repo):
    """Batched tokens are real spend; nothing else in the system sees them."""
    await _submit(repo)
    handler = _RecordingHandler()
    usage = _RecordingUsage()
    results = [BatchResult(custom_id="a", response=_response())]
    provider = _FakeProvider([BatchPoll(status="completed", results=results)])

    await _poller_with_usage(repo, provider, handler, usage).poll_once()

    assert [batch_id for batch_id, _ in usage.calls] == ["b-1"]


async def test_usage_is_not_recorded_when_the_write_back_fails(repo):
    """The job is retried whole, so billing before it succeeds double-counts."""
    await _submit(repo)
    handler = _RecordingHandler(raises=True)
    usage = _RecordingUsage()
    results = [BatchResult(custom_id="a", response=_response())]
    provider = _FakeProvider([BatchPoll(status="completed", results=results)])

    await _poller_with_usage(repo, provider, handler, usage).poll_once()

    assert usage.calls == []
    assert (await repo.get("b-1")).applied_at is None


async def test_failed_batch_records_no_usage(repo):
    await _submit(repo)
    handler = _RecordingHandler()
    usage = _RecordingUsage()
    provider = _FakeProvider([BatchPoll(status="failed", results=[])])

    await _poller_with_usage(repo, provider, handler, usage).poll_once()

    assert usage.calls == []


async def test_a_usage_recording_failure_does_not_strand_the_job(repo):
    """Results are already written back; losing the billing row must not make
    the poller re-apply them forever."""
    await _submit(repo)
    handler = _RecordingHandler()
    usage = _RecordingUsage(raises=True)
    results = [BatchResult(custom_id="a", response=_response())]
    provider = _FakeProvider([BatchPoll(status="completed", results=results)])

    await _poller_with_usage(repo, provider, handler, usage).poll_once()

    job = await repo.get("b-1")
    assert job.status == "applied"
    assert job.applied_at is not None
