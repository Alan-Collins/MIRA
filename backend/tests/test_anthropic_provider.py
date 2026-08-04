"""Translation behavior of ``AnthropicProvider`` against a patched SDK.

The provider is the only place the vendor wire format lives: prompt-cache
breakpoint placement, system-None omission, output_config/tools pass-through,
SDK-content → plain-dict conversion, streaming delta suppression once a tool
call starts, and APIError → LLMProviderError field mapping.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import anthropic
import httpx
import pytest

from mira.llm.base import LLMProviderError, LLMRequest
from mira.llm.providers.anthropic import (
    AnthropicProvider,
    _messages_with_cache,
    _system_with_cache,
)


# ---------------------------------------------------------------------------
# SDK mock helpers
# ---------------------------------------------------------------------------


def _sdk_text_block(text: str) -> MagicMock:
    block = MagicMock()
    block.model_dump.return_value = {"type": "text", "text": text}
    return block


def _sdk_tool_block(id_: str, name: str, inp: dict) -> MagicMock:
    block = MagicMock()
    block.model_dump.return_value = {"type": "tool_use", "id": id_, "name": name, "input": inp}
    return block


def _sdk_response(
    blocks,
    *,
    stop_reason: str = "end_turn",
    model: str = "claude-test",
    input_tokens: int = 10,
    output_tokens: int = 5,
    cache_read: int = 0,
    cache_create: int = 0,
) -> MagicMock:
    resp = MagicMock()
    resp.content = blocks
    resp.stop_reason = stop_reason
    resp.model = model
    resp.usage.input_tokens = input_tokens
    resp.usage.output_tokens = output_tokens
    resp.usage.cache_read_input_tokens = cache_read
    resp.usage.cache_creation_input_tokens = cache_create
    return resp


def _request(**overrides) -> LLMRequest:
    base = dict(
        model="claude-test",
        max_tokens=8096,
        messages=[{"role": "user", "content": "hello"}],
        system="sys",
    )
    base.update(overrides)
    return LLMRequest(**base)


@pytest.fixture
def provider():
    with patch("mira.llm.providers.anthropic.AsyncAnthropic") as MockAnthropic:
        mock_api = MockAnthropic.return_value
        mock_api.messages.create = AsyncMock()
        yield AnthropicProvider(api_key="test-key"), mock_api


# ---------------------------------------------------------------------------
# Response translation
# ---------------------------------------------------------------------------


async def test_generate_converts_content_to_plain_dicts(provider):
    prov, mock_api = provider
    mock_api.messages.create.return_value = _sdk_response(
        [_sdk_text_block("hi"), _sdk_tool_block("tu-1", "t", {"a": 1})],
        stop_reason="tool_use",
        model="claude-x",
        input_tokens=11,
        output_tokens=7,
        cache_read=3,
        cache_create=2,
    )
    resp = await prov.generate(_request())

    assert resp.content == [
        {"type": "text", "text": "hi"},
        {"type": "tool_use", "id": "tu-1", "name": "t", "input": {"a": 1}},
    ]
    assert resp.stop_reason == "tool_use"
    assert resp.model == "claude-x"
    assert resp.usage.input_tokens == 11
    assert resp.usage.output_tokens == 7
    assert resp.usage.cache_read_input_tokens == 3
    assert resp.usage.cache_creation_input_tokens == 2


async def test_output_only_fields_stripped_from_response_content(provider):
    # The SDK models use extra="allow", so the API can attach output-only fields
    # (e.g. structured-output `parsed_output`) to a returned block. Those must be
    # stripped: the block is replayed as *input* on the next tool-loop iteration
    # (and persisted for future turns), where Anthropic rejects unknown keys with
    # "Extra inputs are not permitted".
    text = MagicMock()
    text.model_dump.return_value = {
        "type": "text",
        "text": "ok, unlocking the editor",
        "citations": None,
        "parsed_output": {"x": 1},
    }
    tool = MagicMock()
    tool.model_dump.return_value = {
        "type": "tool_use",
        "id": "tu-1",
        "name": "unlock_editor",
        "input": {},
        "parsed_output": {"y": 2},
    }
    prov, mock_api = provider
    mock_api.messages.create.return_value = _sdk_response(
        [text, tool], stop_reason="tool_use"
    )

    resp = await prov.generate(_request())

    for block in resp.content:
        assert "parsed_output" not in block, block
    assert resp.content[0]["text"] == "ok, unlocking the editor"
    assert resp.content[1] == {
        "type": "tool_use",
        "id": "tu-1",
        "name": "unlock_editor",
        "input": {},
    }


async def test_replayed_history_blocks_stripped_of_output_only_fields(provider):
    # A conversation persisted before the source fix still holds `parsed_output`
    # on stored assistant blocks; outbound sanitation lets it recover rather than
    # 400 forever. tool_result / non-whitelisted blocks pass through untouched.
    prov, mock_api = provider
    mock_api.messages.create.return_value = _sdk_response([_sdk_text_block("ok")])
    dirty_history = [
        {"role": "user", "content": "why does this fail?"},
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "let me check", "parsed_output": {"x": 1}},
                {"type": "tool_use", "id": "tu-1", "name": "run", "input": {},
                 "parsed_output": {"y": 2}},
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "tu-1", "content": "pass"},
            ],
        },
    ]
    await prov.generate(_request(messages=dirty_history, cache=False))

    sent = mock_api.messages.create.call_args.kwargs["messages"]
    assert sent[1]["content"][0] == {"type": "text", "text": "let me check"}
    assert sent[1]["content"][1] == {
        "type": "tool_use", "id": "tu-1", "name": "run", "input": {},
    }
    # tool_result is not in the whitelist → passed through unchanged.
    assert sent[2]["content"][0] == {
        "type": "tool_result", "tool_use_id": "tu-1", "content": "pass",
    }


async def test_generate_defaults_missing_cache_usage_to_zero(provider):
    prov, mock_api = provider
    resp_mock = _sdk_response([_sdk_text_block("hi")])
    # Simulate a provider response lacking the cache usage attributes.
    del resp_mock.usage.cache_read_input_tokens
    del resp_mock.usage.cache_creation_input_tokens
    mock_api.messages.create.return_value = resp_mock

    resp = await prov.generate(_request())
    assert resp.usage.cache_read_input_tokens == 0
    assert resp.usage.cache_creation_input_tokens == 0


# ---------------------------------------------------------------------------
# Param assembly
# ---------------------------------------------------------------------------


async def test_output_config_passed_through(provider):
    prov, mock_api = provider
    mock_api.messages.create.return_value = _sdk_response([_sdk_text_block("{}")])
    output_config = {"format": {"type": "json_schema", "schema": {"type": "object"}}}
    await prov.generate(_request(output_config=output_config))
    assert mock_api.messages.create.call_args.kwargs["output_config"] == output_config


async def test_output_config_omitted_when_none(provider):
    prov, mock_api = provider
    mock_api.messages.create.return_value = _sdk_response([_sdk_text_block("x")])
    await prov.generate(_request())
    assert "output_config" not in mock_api.messages.create.call_args.kwargs


async def test_system_omitted_when_none(provider):
    prov, mock_api = provider
    mock_api.messages.create.return_value = _sdk_response([_sdk_text_block("x")])
    await prov.generate(_request(system=None))
    assert "system" not in mock_api.messages.create.call_args.kwargs


async def test_tools_passed_when_present(provider):
    prov, mock_api = provider
    mock_api.messages.create.return_value = _sdk_response([_sdk_text_block("x")])
    tools = [{"name": "t", "description": "d", "input_schema": {}}]
    await prov.generate(_request(tools=tools))
    assert mock_api.messages.create.call_args.kwargs["tools"] == tools


async def test_tools_omitted_when_none(provider):
    prov, mock_api = provider
    mock_api.messages.create.return_value = _sdk_response([_sdk_text_block("x")])
    await prov.generate(_request(tools=None))
    assert "tools" not in mock_api.messages.create.call_args.kwargs


async def test_cache_places_explicit_breakpoints_not_top_level(provider):
    prov, mock_api = provider
    mock_api.messages.create.return_value = _sdk_response([_sdk_text_block("ok")])
    await prov.generate(_request(
        system="big static persona",
        messages=[
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": "a1"},
            {"role": "user", "content": "u2"},
        ],
        cache=True,
    ))
    kwargs = mock_api.messages.create.call_args.kwargs
    assert "cache_control" not in kwargs
    assert kwargs["system"][-1]["cache_control"] == {"type": "ephemeral"}
    assert kwargs["messages"][-2]["content"][-1]["cache_control"] == {"type": "ephemeral"}


async def test_no_cache_leaves_system_and_messages_untouched(provider):
    prov, mock_api = provider
    mock_api.messages.create.return_value = _sdk_response([_sdk_text_block("ok")])
    msgs = [{"role": "user", "content": "u1"}, {"role": "user", "content": "u2"}]
    await prov.generate(_request(system="sys", messages=msgs, cache=False))
    kwargs = mock_api.messages.create.call_args.kwargs
    assert kwargs["system"] == "sys"
    assert kwargs["messages"] == msgs


# ---------------------------------------------------------------------------
# Error wrapping
# ---------------------------------------------------------------------------


async def test_api_error_wrapped_to_provider_error(provider):
    prov, mock_api = provider
    response = httpx.Response(
        500,
        json={
            "type": "error",
            "error": {"type": "api_error", "message": "Internal server error"},
            "request_id": "req_test_123",
        },
        request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"),
    )
    mock_api.messages.create.side_effect = anthropic.InternalServerError(
        "Error code: 500", response=response, body=response.json()
    )

    with pytest.raises(LLMProviderError) as exc_info:
        await prov.generate(_request())

    err = exc_info.value
    assert err.status_code == 500
    assert err.error_type == "api_error"
    assert err.request_id == "req_test_123"
    assert str(err) == "Internal server error"


# ---------------------------------------------------------------------------
# Streaming (on_delta)
# ---------------------------------------------------------------------------


def _text_delta_event(text: str) -> MagicMock:
    event = MagicMock()
    event.type = "content_block_delta"
    event.delta.type = "text_delta"
    event.delta.text = text
    return event


def _tool_use_start_event() -> MagicMock:
    event = MagicMock()
    event.type = "content_block_start"
    event.content_block.type = "tool_use"
    return event


class _FakeStream:
    def __init__(self, events, final_message, error_at=None, error=None):
        self._events = events
        self._final = final_message
        self._error_at = error_at
        self._error = error

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for i, event in enumerate(self._events):
            if self._error_at is not None and i == self._error_at:
                raise self._error
            yield event

    async def get_final_message(self):
        return self._final


class _FakeStreamManager:
    def __init__(self, events, final_message, error_at=None, error=None):
        self._stream = _FakeStream(events, final_message, error_at=error_at, error=error)

    async def __aenter__(self):
        return self._stream

    async def __aexit__(self, *args):
        return False


async def test_streaming_forwards_text_deltas_in_order(provider):
    prov, mock_api = provider
    final = _sdk_response([_sdk_text_block("Hello there")])
    mock_api.messages.stream = MagicMock(
        return_value=_FakeStreamManager(
            [_text_delta_event("Hello"), _text_delta_event(" there")], final
        )
    )
    deltas: list[str] = []

    async def on_delta(text):
        deltas.append(text)

    resp = await prov.generate(_request(), on_delta=on_delta)
    assert deltas == ["Hello", " there"]
    assert resp.content == [{"type": "text", "text": "Hello there"}]
    mock_api.messages.create.assert_not_called()


async def test_streaming_suppresses_deltas_after_tool_use_starts(provider):
    prov, mock_api = provider
    final = _sdk_response(
        [_sdk_text_block("Let me check"), _sdk_tool_block("tu-1", "t", {})],
        stop_reason="tool_use",
    )
    mock_api.messages.stream = MagicMock(
        return_value=_FakeStreamManager(
            [
                _text_delta_event("Let me check"),
                _tool_use_start_event(),
                _text_delta_event("internal-after-tool"),
            ],
            final,
        )
    )
    deltas: list[str] = []

    async def on_delta(text):
        deltas.append(text)

    await prov.generate(_request(), on_delta=on_delta)
    # The preamble is forwarded; text after the tool block is suppressed.
    assert deltas == ["Let me check"]


async def test_streaming_wraps_mid_stream_api_error(provider):
    prov, mock_api = provider
    response = httpx.Response(
        529,
        json={"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}},
        request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"),
    )
    error = anthropic.APIStatusError("overloaded", response=response, body=response.json())
    final = _sdk_response([_sdk_text_block("never reached")])
    mock_api.messages.stream = MagicMock(
        return_value=_FakeStreamManager(
            [_text_delta_event("par"), _text_delta_event("tial")], final, error_at=1, error=error
        )
    )
    deltas: list[str] = []

    async def on_delta(text):
        deltas.append(text)

    with pytest.raises(LLMProviderError) as exc_info:
        await prov.generate(_request(), on_delta=on_delta)
    assert deltas == ["par"]
    assert exc_info.value.status_code == 529
    assert exc_info.value.error_type == "overloaded_error"


# ---------------------------------------------------------------------------
# Prompt-caching breakpoint helpers
# ---------------------------------------------------------------------------


def test_system_with_cache_wraps_string_and_marks_last_block():
    out = _system_with_cache("persona text")
    assert out == [
        {"type": "text", "text": "persona text", "cache_control": {"type": "ephemeral"}}
    ]


def test_system_with_cache_marks_last_block_of_list():
    out = _system_with_cache([{"type": "text", "text": "a"}, {"type": "text", "text": "b"}])
    assert out[0] == {"type": "text", "text": "a"}
    assert out[-1]["cache_control"] == {"type": "ephemeral"}


def test_system_with_cache_none_stays_none():
    assert _system_with_cache(None) is None


def test_messages_with_cache_anchors_on_second_to_last_message():
    msgs = [
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "<ctx>u2"},
    ]
    out = _messages_with_cache(msgs)
    assert out[-1] == {"role": "user", "content": "<ctx>u2"}
    assert out[-2]["content"][-1]["cache_control"] == {"type": "ephemeral"}


def test_messages_with_cache_marks_last_block_of_list_content():
    msgs = [
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t1"}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1"}]},
        {"role": "user", "content": "fresh"},
    ]
    out = _messages_with_cache(msgs)
    assert out[-2]["content"][-1]["cache_control"] == {"type": "ephemeral"}


def test_messages_with_cache_noop_for_single_message():
    msgs = [{"role": "user", "content": "only"}]
    assert _messages_with_cache(msgs) == msgs


# ---------------------------------------------------------------------------
# Exact-model pin (MIRA_ANTHROPIC_MODEL) — provider-scoped, wins over the tier
# ---------------------------------------------------------------------------


def test_create_reads_model_pin_from_env(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("MIRA_ANTHROPIC_MODEL", "claude-custom")
    prov = AnthropicProvider.create()
    assert prov.model_for_tier("balanced") == "claude-custom"
    assert prov.model_for_tier("best") == "claude-custom"


def test_unpinned_provider_resolves_tier_models(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.delenv("MIRA_ANTHROPIC_MODEL", raising=False)
    prov = AnthropicProvider.create()
    assert prov.model_for_tier("best") == "claude-opus-4-8"
    assert prov.model_for_tier("fast") == "claude-haiku-4-5"
