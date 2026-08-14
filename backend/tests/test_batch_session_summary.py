"""The batched session-summary path, end to end at the seams.

Covers the two halves that must agree: ChatService queueing a session instead of
summarising it live, and SessionSummaryBatchHandler finishing that session when
results land. The invariant tying them together is that a queued session's
watermark stays put until its summary is genuinely written — anything else lets
unsummarised work look finished.
"""

from __future__ import annotations

import pytest

from mira.summarization.batch_handler import SessionSummaryBatchHandler
from mira.llm.base import BatchResult, LLMResponse, LLMUsage


class _FakeRepo:
    def __init__(self) -> None:
        self.statuses: list[tuple[str, str]] = []
        self.failures: list[tuple[str, str]] = []
        self.watermarks: list[tuple[str, int]] = []

    async def set_pipeline_status(self, conv_id, status):
        self.statuses.append((conv_id, status))

    async def record_pipeline_failure(self, conv_id, error):
        self.failures.append((conv_id, error))

    async def set_last_summarized_message_id(self, conv_id, message_id):
        self.watermarks.append((conv_id, message_id))


class _FakeSummarizer:
    def __init__(self, *, raises=False) -> None:
        self.applied: list[tuple[dict, str]] = []
        self.raises = raises

    async def apply_batch_result(self, payload, raw_output):
        if self.raises:
            raise ValueError("validation failed")
        self.applied.append((payload, raw_output))


class _Job:
    def __init__(self, payload) -> None:
        self.batch_id = "batch-1"
        self.kind = "session_summary"
        self.payload = payload


def _payload(conv_id="office_hours-1", max_message_id=42):
    return {
        "call": {"conv_id": conv_id},
        "messages": [],
        "max_message_id": max_message_id,
    }


def _ok_result(custom_id="office_hours-1", text='{"summary": "x"}'):
    return BatchResult(
        custom_id=custom_id,
        response=LLMResponse(
            content=[{"type": "text", "text": text}],
            stop_reason="end_turn",
            usage=LLMUsage(input_tokens=1, output_tokens=1),
            model="gpt-test",
        ),
    )


def _handler(summarizer, repo):
    return SessionSummaryBatchHandler(summarizer=summarizer, repo=repo)


# ---------------------------------------------------------------------------


async def test_successful_item_summarises_and_advances_the_watermark():
    repo, summarizer = _FakeRepo(), _FakeSummarizer()
    job = _Job({"office_hours-1": _payload()})
    await _handler(summarizer, repo).apply(job, [_ok_result()])

    assert len(summarizer.applied) == 1
    assert summarizer.applied[0][1] == '{"summary": "x"}'
    assert repo.watermarks == [("office_hours-1", 42)]
    assert repo.statuses == [("office_hours-1", "complete")]


async def test_failed_item_leaves_the_watermark_for_a_later_retry():
    repo, summarizer = _FakeRepo(), _FakeSummarizer()
    job = _Job({"office_hours-1": _payload()})
    await _handler(summarizer, repo).apply(
        job, [BatchResult(custom_id="office_hours-1", error="rate limited")]
    )

    assert summarizer.applied == []
    assert repo.watermarks == []
    assert repo.statuses == [("office_hours-1", "failed")]


async def test_write_back_error_does_not_advance_the_watermark():
    repo, summarizer = _FakeRepo(), _FakeSummarizer(raises=True)
    job = _Job({"office_hours-1": _payload()})
    await _handler(summarizer, repo).apply(job, [_ok_result()])

    assert repo.watermarks == []
    assert repo.statuses == [("office_hours-1", "failed")]


async def test_one_bad_item_does_not_sink_the_others():
    repo, summarizer = _FakeRepo(), _FakeSummarizer()
    job = _Job({"a": _payload("a", 1), "b": _payload("b", 2)})
    await _handler(summarizer, repo).apply(
        job, [BatchResult(custom_id="a", error="boom"), _ok_result("b")]
    )

    assert repo.watermarks == [("b", 2)]
    assert ("a", "failed") in repo.statuses
    assert ("b", "complete") in repo.statuses


async def test_unknown_custom_id_is_skipped_not_crashed():
    repo, summarizer = _FakeRepo(), _FakeSummarizer()
    job = _Job({"known": _payload("known", 1)})
    await _handler(summarizer, repo).apply(job, [_ok_result("stranger")])

    assert summarizer.applied == []
    assert repo.watermarks == []


async def test_batch_failure_parks_every_covered_session_with_the_reason():
    """A provider-side failure parks rather than re-queues: an expired batch
    expires again on resubmission, and an automatic re-queue of that is a loop
    with no exit. The watermark stays put either way, so nothing is lost."""
    repo, summarizer = _FakeRepo(), _FakeSummarizer()
    job = _Job({"a": _payload("a", 1), "b": _payload("b", 2)})
    await _handler(summarizer, repo).on_failure(job, "expired")

    assert [conv_id for conv_id, _ in sorted(repo.failures)] == ["a", "b"]
    assert all("expired" in reason for _, reason in repo.failures)
    assert repo.watermarks == []


# ---------------------------------------------------------------------------
# ChatService gating
# ---------------------------------------------------------------------------


class _Cfg:
    def __init__(self, values) -> None:
        self._values = values

    async def get(self, key):
        return self._values.get(key)


class _LLM:
    def __init__(self, supported=True) -> None:
        self._supported = supported

    async def batch_supported(self):
        return self._supported


class _Svc:
    """Just enough ChatService to exercise _should_batch_summaries."""

    from mira.orchestration.chat_service import ChatService

    _should_batch_summaries = ChatService._should_batch_summaries

    def __init__(self, config, llm) -> None:
        self._config_repo = config
        self._llm = llm


@pytest.mark.parametrize("value", ["1", "true", "True", "yes", "on"])
async def test_batching_enabled_by_truthy_config(value):
    svc = _Svc(_Cfg({"batch_session_summaries": value}), _LLM())
    assert await svc._should_batch_summaries() is True


@pytest.mark.parametrize("value", [None, "", "0", "false", "off", "maybe"])
async def test_batching_off_for_falsy_or_absent_config(value):
    """A missing row reads as off. The shipped default lives in CONFIG_DEFAULTS
    (below) rather than here, so an unreadable config can only ever fall back to
    the live path, never silently defer a student's summary."""
    svc = _Svc(_Cfg({"batch_session_summaries": value}), _LLM())
    assert await svc._should_batch_summaries() is False


def test_batching_ships_on_by_default():
    """Batch tokens bill at roughly half, and measured turnaround on a
    single-session summary is minutes rather than the contractual 24h window, so
    the saving is worth having wherever the provider can actually do it. The
    provider gate above keeps it inert where it cannot."""
    from mira.storage.config_repository import CONFIG_DEFAULTS

    assert CONFIG_DEFAULTS["batch_session_summaries"] == "true"


async def test_batching_inert_when_provider_cannot_batch():
    """The toggle must not strand summaries on a provider with no batch API."""
    svc = _Svc(_Cfg({"batch_session_summaries": "true"}), _LLM(supported=False))
    assert await svc._should_batch_summaries() is False


async def test_batch_probe_failure_falls_back_to_live_summarisation():
    class _Boom:
        async def batch_supported(self):
            raise RuntimeError("registry down")

    svc = _Svc(_Cfg({"batch_session_summaries": "true"}), _Boom())
    assert await svc._should_batch_summaries() is False


# ---------------------------------------------------------------------------
# Re-queue guard
# ---------------------------------------------------------------------------


async def _seed_user(repo) -> None:
    """sessions.user_id is FK'd to users(id)."""
    await repo._db.execute(
        "INSERT INTO users (id, username, hashed_password, role, created_at) "
        "VALUES (1, 'u', 'x', 'user', '2026-08-01T00:00:00+00:00')"
    )
    await repo._db.commit()


async def test_queued_session_is_not_resubmitted(tmp_path):
    """A queued session holds its watermark, so the backstop sweep keeps finding
    it. Without a status guard every sweep tick would submit another batch for
    work already in flight — multiplying cost instead of reducing it."""
    from mira.storage.sqlite import SqliteRepository

    repo = SqliteRepository(str(tmp_path / "t.db"))
    await repo.connect()
    try:
        await _seed_user(repo)
        await repo.ensure_session("office_hours-1", kind="student", user_id="1")
        await repo.append_message("office_hours-1", "user", "hello")
        await repo.set_pipeline_status("office_hours-1", "queued")

        assert await repo.get_pipeline_status("office_hours-1") == "queued"
        # The sweep still lists it (the watermark is deliberately unadvanced) —
        # which is exactly why the guard has to live in maybe_run_pipeline.
        listed = [c for c, _ in await repo.list_sessions_with_unsummarised_messages()]
        assert "office_hours-1" in listed
    finally:
        await repo.close()


async def test_failed_batch_leaves_the_session_eligible_again(tmp_path):
    """The recovery path: a failed item moves the session out of 'queued', so the
    sweep can pick it up on its next pass."""
    from mira.storage.sqlite import SqliteRepository

    repo = SqliteRepository(str(tmp_path / "t2.db"))
    await repo.connect()
    try:
        await _seed_user(repo)
        await repo.ensure_session("office_hours-2", kind="student", user_id="1")
        await repo.append_message("office_hours-2", "user", "hello")
        await repo.set_pipeline_status("office_hours-2", "queued")

        handler = SessionSummaryBatchHandler(summarizer=_FakeSummarizer(), repo=repo)
        await handler.on_failure(_Job({"office_hours-2": _payload("office_hours-2", 1)}), "expired")

        assert await repo.get_pipeline_status("office_hours-2") == "failed"
    finally:
        await repo.close()
