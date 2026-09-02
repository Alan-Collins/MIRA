"""``OpenAIResponsesProvider`` batch submission and polling.

OpenAI's Batch API takes a JSONL *file* of request envelopes, returns a batch
id, and later exposes an output file of per-item response envelopes. The
provider's job is to reuse the exact same request translation as a live call
(so a batched turn cannot drift from an interactive one) and to normalize
OpenAI's batch statuses onto ``BatchPoll``.
"""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

import pytest

from mira.llm.base import BatchRequestItem, LLMRequest
from mira.llm.providers.openai_responses import OpenAIResponsesProvider


# ---------------------------------------------------------------------------
# Fake AsyncOpenAI: files.create / batches.create / batches.retrieve / files.content
# ---------------------------------------------------------------------------


class _FakeFiles:
    def __init__(self) -> None:
        self.uploaded: list[bytes] = []
        self.contents: dict[str, str] = {}

    async def create(self, *, file, purpose):
        self.uploaded.append(file[1] if isinstance(file, tuple) else file)
        self.purpose = purpose
        return NS(id="file-in-1")

    async def content(self, file_id):
        return NS(text=self.contents.get(file_id, ""))


class _FakeBatches:
    def __init__(self) -> None:
        self.created: list[dict] = []
        self.retrieved: list[str] = []
        self.result: object = None

    async def create(self, **kwargs):
        self.created.append(kwargs)
        return NS(id="batch-1")

    async def retrieve(self, batch_id):
        self.retrieved.append(batch_id)
        return self.result


class _FakeClient:
    def __init__(self) -> None:
        self.files = _FakeFiles()
        self.batches = _FakeBatches()


@pytest.fixture
def provider():
    prov = OpenAIResponsesProvider(api_key="test-key")
    fake = _FakeClient()
    prov._client = fake  # type: ignore[attr-defined]
    return prov, fake


def _item(custom_id="a", text="hello") -> BatchRequestItem:
    return BatchRequestItem(
        custom_id=custom_id,
        request=LLMRequest(
            model="gpt-test",
            max_tokens=100,
            messages=[{"role": "user", "content": text}],
            system="sys",
        ),
    )


def _uploaded_lines(fake) -> list[dict]:
    raw = fake.files.uploaded[-1]
    text = raw.decode() if isinstance(raw, bytes) else raw
    return [json.loads(line) for line in text.strip().split("\n")]


# ---------------------------------------------------------------------------
# Capability + submission
# ---------------------------------------------------------------------------


def test_provider_declares_batch_support():
    assert OpenAIResponsesProvider.SUPPORTS_BATCH is True


async def test_submit_uploads_jsonl_and_returns_batch_id(provider):
    prov, fake = provider
    batch_id = await prov.submit_batch([_item("a"), _item("b", "second")])
    assert batch_id == "batch-1"
    lines = _uploaded_lines(fake)
    assert [line["custom_id"] for line in lines] == ["a", "b"]
    assert {line["method"] for line in lines} == {"POST"}
    assert {line["url"] for line in lines} == {"/v1/responses"}


async def test_submitted_body_matches_a_live_call(provider):
    """A batched turn must be the same request as an interactive one, or results
    drift from what the pipeline produces when batching is off."""
    prov, fake = provider
    item = _item("a")
    await prov.submit_batch([item])
    body = _uploaded_lines(fake)[0]["body"]
    live = prov._build_params(item.request)
    # Streaming is the only legitimate difference (batch is never streamed).
    assert body == live


async def test_submit_targets_the_batch_endpoint_and_window(provider):
    prov, fake = provider
    await prov.submit_batch([_item("a")])
    created = fake.batches.created[-1]
    assert created["endpoint"] == "/v1/responses"
    assert created["completion_window"] == "24h"
    assert created["input_file_id"] == "file-in-1"
    assert fake.files.purpose == "batch"


async def test_submit_rejects_duplicate_custom_ids(provider):
    prov, _ = provider
    with pytest.raises(ValueError, match="custom_id"):
        await prov.submit_batch([_item("dup"), _item("dup")])


async def test_submit_rejects_an_empty_batch(provider):
    prov, _ = provider
    with pytest.raises(ValueError):
        await prov.submit_batch([])


# ---------------------------------------------------------------------------
# Polling
# ---------------------------------------------------------------------------


async def test_poll_in_progress_reports_no_results(provider):
    prov, fake = provider
    fake.batches.result = NS(status="in_progress", output_file_id=None, error_file_id=None)
    poll = await prov.poll_batch("batch-1")
    assert poll.status == "in_progress"
    assert poll.is_terminal is False
    assert poll.results == []


async def test_poll_completed_parses_results(provider):
    prov, fake = provider
    fake.batches.result = NS(status="completed", output_file_id="file-out-1", error_file_id=None)
    fake.files.contents["file-out-1"] = json.dumps({
        "custom_id": "a",
        "response": {
            "status_code": 200,
            "body": {
                "model": "gpt-test",
                "status": "completed",
                "output": [
                    {"type": "message",
                     "content": [{"type": "output_text", "text": "batched hi"}]}
                ],
                "usage": {"input_tokens": 10, "output_tokens": 3,
                          "input_tokens_details": {"cached_tokens": 6}},
            },
        },
    })
    poll = await prov.poll_batch("batch-1")
    assert poll.is_terminal is True
    assert len(poll.results) == 1
    result = poll.results[0]
    assert result.custom_id == "a"
    assert result.succeeded is True
    assert result.response.content == [{"type": "text", "text": "batched hi"}]
    assert result.response.stop_reason == "end_turn"
    # Same disjoint-usage rule as a live call: 10 total - 6 cached = 4 uncached.
    assert result.response.usage.input_tokens == 4
    assert result.response.usage.cache_read_input_tokens == 6


async def test_poll_completed_surfaces_per_item_errors(provider):
    prov, fake = provider
    fake.batches.result = NS(status="completed", output_file_id="file-out-1", error_file_id=None)
    fake.files.contents["file-out-1"] = json.dumps({
        "custom_id": "a",
        "response": {"status_code": 429, "body": {"error": {"message": "rate limited"}}},
    })
    poll = await prov.poll_batch("batch-1")
    assert poll.results[0].succeeded is False
    assert "rate limited" in poll.results[0].error


async def test_poll_reads_the_error_file_too(provider):
    """Items that never ran land in the error file, not the output file."""
    prov, fake = provider
    fake.batches.result = NS(status="completed", output_file_id=None, error_file_id="file-err-1")
    fake.files.contents["file-err-1"] = json.dumps({
        "custom_id": "b",
        "error": {"message": "invalid request"},
    })
    poll = await prov.poll_batch("batch-1")
    assert poll.results[0].custom_id == "b"
    assert poll.results[0].succeeded is False
    assert "invalid request" in poll.results[0].error


async def test_poll_normalizes_failed_and_expired(provider):
    prov, fake = provider
    for raw in ("failed", "expired", "cancelled"):
        fake.batches.result = NS(status=raw, output_file_id=None, error_file_id=None)
        poll = await prov.poll_batch("batch-1")
        assert poll.status == raw
        assert poll.is_terminal is True


async def test_poll_tolerates_blank_lines_in_output(provider):
    prov, fake = provider
    fake.batches.result = NS(status="completed", output_file_id="file-out-1", error_file_id=None)
    fake.files.contents["file-out-1"] = "\n\n"
    poll = await prov.poll_batch("batch-1")
    assert poll.results == []


# ---------------------------------------------------------------------------
# Provider-reported timing
# ---------------------------------------------------------------------------


async def test_poll_surfaces_provider_timestamps(provider):
    """Real turnaround comes from OpenAI's own clock, not from when we polled."""
    prov, fake = provider
    fake.batches.result = NS(
        status="completed", output_file_id=None, error_file_id=None,
        created_at=1754006400, completed_at=1754006490,
    )
    poll = await prov.poll_batch("batch-1")
    assert poll.provider_submitted_at == 1754006400
    assert poll.provider_completed_at == 1754006490


async def test_poll_uses_the_matching_terminal_timestamp(provider):
    """A failed/expired batch reports its end time under its own field."""
    prov, fake = provider
    for status, field in (
        ("failed", "failed_at"), ("expired", "expired_at"), ("cancelled", "cancelled_at")
    ):
        attrs = {"status": status, "output_file_id": None, "error_file_id": None,
                 "created_at": 1000, "completed_at": None, field: 1300}
        fake.batches.result = NS(**attrs)
        poll = await prov.poll_batch("batch-1")
        assert poll.provider_completed_at == 1300, status


async def test_poll_timestamps_absent_when_provider_omits_them(provider):
    prov, fake = provider
    fake.batches.result = NS(status="completed", output_file_id=None, error_file_id=None)
    poll = await prov.poll_batch("batch-1")
    assert poll.provider_submitted_at is None
    assert poll.provider_completed_at is None


async def test_in_progress_poll_carries_no_completion_timestamp(provider):
    prov, fake = provider
    fake.batches.result = NS(status="in_progress", output_file_id=None,
                             error_file_id=None, created_at=1000)
    poll = await prov.poll_batch("batch-1")
    assert poll.provider_completed_at is None


# ---------------------------------------------------------------------------
# Separate batch deployment (Azure: batch needs its own SKU, hence its own
# deployment name, and possibly its own resource)
# ---------------------------------------------------------------------------


def test_batch_client_is_the_live_client_by_default():
    """With no batch endpoint configured, batch work rides the live client."""
    prov = OpenAIResponsesProvider(api_key="k")
    assert prov._batch_client is prov._client


def test_a_batch_base_url_builds_a_second_client():
    prov = OpenAIResponsesProvider(
        api_key="k",
        base_url="https://live.example/v1",
        batch_base_url="https://batch.example/v1",
    )
    assert prov._batch_client is not prov._client
    assert str(prov._batch_client.base_url).rstrip("/") == "https://batch.example/v1"
    assert str(prov._client.base_url).rstrip("/") == "https://live.example/v1"


def test_a_batch_key_alone_reuses_the_live_base_url():
    """Same resource, different key: the endpoint must not silently reset."""
    prov = OpenAIResponsesProvider(
        api_key="k", base_url="https://live.example/v1", batch_api_key="k2",
    )
    assert prov._batch_client is not prov._client
    assert str(prov._batch_client.base_url).rstrip("/") == "https://live.example/v1"
    assert prov._batch_client.api_key == "k2"


async def test_batch_model_override_replaces_the_model_on_every_line(provider):
    """Azure rejects a real-time deployment for batch, so every batched line must
    address the batch deployment rather than the live one."""
    prov, fake = provider
    prov._batch_model_pin = "terra-batch-deployment"
    await prov.submit_batch([_item("a"), _item("b", "second")])
    lines = _uploaded_lines(fake)
    assert [line["body"]["model"] for line in lines] == [
        "terra-batch-deployment",
        "terra-batch-deployment",
    ]


async def test_batch_model_override_changes_nothing_else(provider):
    """Only the deployment name may differ; a batched turn must otherwise be the
    same request as the live call it replaces."""
    prov, fake = provider
    item = _item("a")
    prov._batch_model_pin = "terra-batch-deployment"
    await prov.submit_batch([item])
    body = _uploaded_lines(fake)[0]["body"]
    live = prov._build_params(item.request)
    assert body.pop("model") == "terra-batch-deployment"
    assert live.pop("model") == "gpt-test"
    assert body == live


async def test_batch_model_override_wins_over_a_caller_supplied_model(provider):
    """The summarizer bakes the *live* model into its batch kwargs, so an
    override that merely filled a gap would still hit the wrong deployment."""
    prov, fake = provider
    prov._batch_model_pin = "terra-batch-deployment"
    await prov.submit_batch([_item("a")])
    assert _uploaded_lines(fake)[0]["body"]["model"] == "terra-batch-deployment"


async def test_submit_and_poll_go_through_the_batch_client():
    """Files, batches and result downloads all belong to the batch resource; a
    batch submitted on one endpoint cannot be polled on another."""
    prov = OpenAIResponsesProvider(api_key="k", batch_base_url="https://batch.example/v1")
    live, batch = _FakeClient(), _FakeClient()
    prov._client = live  # type: ignore[attr-defined]
    prov._batch_client_override = batch  # type: ignore[attr-defined]

    await prov.submit_batch([_item("a")])
    assert batch.files.uploaded and not live.files.uploaded
    assert batch.batches.created and not live.batches.created

    batch.batches.result = NS(status="in_progress", created_at=1, output_file_id=None,
                              error_file_id=None)
    await prov.poll_batch("batch-1")
    assert batch.batches.retrieved == ["batch-1"]
    assert live.batches.retrieved == []


def test_create_reads_the_batch_env(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-live")
    monkeypatch.setenv("MIRA_OPENAI_MODEL", "live-deployment")
    monkeypatch.setenv("MIRA_OPENAI_BATCH_MODEL", "batch-deployment")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://live.example/v1")
    monkeypatch.setenv("OPENAI_BATCH_BASE_URL", "https://batch.example/v1")
    monkeypatch.setenv("OPENAI_BATCH_API_KEY", "sk-batch")
    prov = OpenAIResponsesProvider.create()
    assert prov.model_for_tier("balanced") == "live-deployment"
    assert prov._batch_model_pin == "batch-deployment"
    assert str(prov._batch_client.base_url).rstrip("/") == "https://batch.example/v1"
    assert prov._batch_client.api_key == "sk-batch"


def test_create_without_batch_env_keeps_one_client_and_one_model(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-live")
    monkeypatch.setenv("MIRA_OPENAI_MODEL", "live-deployment")
    monkeypatch.delenv("MIRA_OPENAI_BATCH_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_BATCH_BASE_URL", raising=False)
    monkeypatch.delenv("OPENAI_BATCH_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    prov = OpenAIResponsesProvider.create()
    assert prov._batch_model_pin is None
    assert prov._batch_client is prov._client
