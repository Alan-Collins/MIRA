"""Translation behavior of ``OpenAIProvider`` against a hand-written fake SDK.

The provider is the only place OpenAI's Chat Completions wire format lives, so
these tests pin the internal (Anthropic-shaped) ⇄ OpenAI translation in both
directions: system flattening, tool-schema mapping, the multi-tool-result split
(footgun 2), ``cache_control`` stripping (footgun 1), response_format mapping,
response/usage/finish_reason translation, streaming delta suppression + tool-call
fragment assembly, and SDK-error → ``LLMProviderError`` wrapping.

Per repo convention the fakes are small hand-built classes / ``SimpleNamespace``
factories — never ``MagicMock`` for the response shapes.
"""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

import httpx
import openai
import pytest

from mira.llm.base import LLMProviderError, LLMRequest, LLMResponse
from mira.llm.providers.openai import OpenAIProvider


# ---------------------------------------------------------------------------
# Fake AsyncOpenAI (records create() kwargs, returns canned objects)
# ---------------------------------------------------------------------------


class _FakeCompletions:
    def __init__(self) -> None:
        self.result: object = None
        self.error: Exception | None = None
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result


class _FakeClient:
    def __init__(self) -> None:
        self.completions = _FakeCompletions()
        self.chat = NS(completions=self.completions)


class _FakeStream:
    """Async-iterable stand-in for the SDK's ``AsyncStream`` of chunks."""

    def __init__(self, chunks, *, error_at=None, error=None) -> None:
        self._chunks = chunks
        self._error_at = error_at
        self._error = error

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for i, chunk in enumerate(self._chunks):
            if self._error_at is not None and i == self._error_at:
                raise self._error
            yield chunk


# ---- Canned non-streaming response factories ------------------------------


def _usage(prompt=10, completion=5, cached=None):
    details = NS(cached_tokens=cached) if cached is not None else None
    return NS(prompt_tokens=prompt, completion_tokens=completion, prompt_tokens_details=details)


def _tool_call(id_, name, arguments):
    return NS(id=id_, type="function", function=NS(name=name, arguments=arguments))


def _completion(*, content=None, tool_calls=None, finish_reason="stop", usage=None, model="gpt-test"):
    message = NS(content=content, tool_calls=tool_calls)
    choice = NS(message=message, finish_reason=finish_reason)
    return NS(choices=[choice], usage=usage if usage is not None else _usage(), model=model)


# ---- Canned streaming chunk factories -------------------------------------


def _tc_delta(index, id_=None, name=None, arguments=None):
    return NS(index=index, id=id_, function=NS(name=name, arguments=arguments))


def _chunk(*, content=None, tool_calls=None, finish_reason=None, usage=None, model="gpt-test"):
    delta = NS(content=content, tool_calls=tool_calls)
    choice = NS(delta=delta, finish_reason=finish_reason)
    return NS(choices=[choice], usage=usage, model=model)


def _usage_chunk(prompt=10, completion=5, cached=None, model="gpt-test"):
    return NS(choices=[], usage=_usage(prompt, completion, cached), model=model)


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def provider():
    prov = OpenAIProvider(api_key="test-key")
    fake = _FakeClient()
    prov._client = fake  # type: ignore[attr-defined]
    return prov, fake


def _request(**overrides) -> LLMRequest:
    base = dict(
        model="gpt-test",
        max_tokens=8096,
        messages=[{"role": "user", "content": "hello"}],
        system="sys",
    )
    base.update(overrides)
    return LLMRequest(**base)


def _last_kwargs(fake) -> dict:
    return fake.completions.calls[-1]


# ---------------------------------------------------------------------------
# Request translation — system / token param / basics
# ---------------------------------------------------------------------------


async def test_system_string_becomes_leading_system_message(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="hi")
    await prov.generate(_request(system="be nice"))
    msgs = _last_kwargs(fake)["messages"]
    assert msgs[0] == {"role": "system", "content": "be nice"}
    assert msgs[1] == {"role": "user", "content": "hello"}


async def test_system_block_list_is_flattened(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="hi")
    system = [
        {"type": "text", "text": "part one"},
        {"type": "text", "text": "part two", "cache_control": {"type": "ephemeral"}},
    ]
    await prov.generate(_request(system=system))
    sys_msg = _last_kwargs(fake)["messages"][0]
    assert sys_msg["role"] == "system"
    assert "part one" in sys_msg["content"] and "part two" in sys_msg["content"]
    # cache_control text must not leak into the flattened system content.
    assert "cache_control" not in sys_msg["content"]


async def test_system_none_emits_no_system_message(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="hi")
    await prov.generate(_request(system=None))
    msgs = _last_kwargs(fake)["messages"]
    assert all(m["role"] != "system" for m in msgs)


async def test_uses_max_completion_tokens_not_max_tokens(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="hi")
    await prov.generate(_request(max_tokens=1234))
    kwargs = _last_kwargs(fake)
    assert kwargs["max_completion_tokens"] == 1234
    assert "max_tokens" not in kwargs


async def test_no_cache_params_outbound(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="hi")
    await prov.generate(_request(cache=True))
    payload = json.dumps(_last_kwargs(fake), default=str)
    assert "cache_control" not in payload


# ---------------------------------------------------------------------------
# Request translation — tools / response_format
# ---------------------------------------------------------------------------


async def test_tools_mapped_to_function_schema(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="hi")
    tools = [{"name": "lookup", "description": "find it", "input_schema": {"type": "object"}}]
    await prov.generate(_request(tools=tools))
    assert _last_kwargs(fake)["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "lookup",
                "description": "find it",
                "parameters": {"type": "object"},
            },
        }
    ]


async def test_tools_omitted_when_none(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="hi")
    await prov.generate(_request(tools=None))
    assert "tools" not in _last_kwargs(fake)


async def test_reasoning_effort_never_sent_with_tools(provider):
    # This provider is scoped to local / OpenAI-compatible servers. The old
    # gpt-5.6-only reasoning_effort="none" tool hack is gone: real OpenAI gpt
    # (which needs it, yet terra rejects tools *with* it) goes through the
    # Responses provider instead, and local servers don't want it.
    prov, fake = provider
    fake.completions.result = _completion(content="hi")
    tools = [{"name": "lookup", "description": "find it", "input_schema": {"type": "object"}}]
    await prov.generate(_request(tools=tools))
    assert "reasoning_effort" not in _last_kwargs(fake)


async def test_reasoning_effort_never_sent_without_tools(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="hi")
    await prov.generate(_request(tools=None))
    assert "reasoning_effort" not in _last_kwargs(fake)


async def test_output_config_mapped_to_response_format(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="{}")
    schema = {"type": "object", "properties": {"x": {"type": "string"}}}
    await prov.generate(
        _request(output_config={"format": {"type": "json_schema", "schema": schema}})
    )
    assert _last_kwargs(fake)["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "response", "schema": schema},
    }


async def test_response_format_omitted_when_no_output_config(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="hi")
    await prov.generate(_request())
    assert "response_format" not in _last_kwargs(fake)


# ---------------------------------------------------------------------------
# Request translation — messages, tool cycles, multi-tool-result splitting
# ---------------------------------------------------------------------------


async def test_assistant_tool_use_becomes_tool_calls(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="ok")
    messages = [
        {"role": "user", "content": "do it"},
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "Let me check"},
                {"type": "tool_use", "id": "tu-1", "name": "search", "input": {"q": "cats"}},
            ],
        },
    ]
    await prov.generate(_request(messages=messages))
    out = _last_kwargs(fake)["messages"]
    asst = out[-1]
    assert asst["role"] == "assistant"
    assert asst["content"] == "Let me check"
    assert asst["tool_calls"] == [
        {
            "id": "tu-1",
            "type": "function",
            "function": {"name": "search", "arguments": json.dumps({"q": "cats"})},
        }
    ]


async def test_multi_tool_results_split_and_ordered(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="done")
    messages = [
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "a", "name": "t1", "input": {}},
                {"type": "tool_use", "id": "b", "name": "t2", "input": {}},
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "a", "content": "res-a"},
                {"type": "tool_result", "tool_use_id": "b", "content": "res-b"},
                {"type": "text", "text": "now continue"},
            ],
        },
    ]
    await prov.generate(_request(system=None, messages=messages))
    out = _last_kwargs(fake)["messages"]
    # assistant(tool_calls) -> tool msg a -> tool msg b -> trailing user text
    assert out[0]["role"] == "assistant" and len(out[0]["tool_calls"]) == 2
    assert out[1] == {"role": "tool", "tool_call_id": "a", "content": "res-a"}
    assert out[2] == {"role": "tool", "tool_call_id": "b", "content": "res-b"}
    assert out[3] == {"role": "user", "content": "now continue"}


async def test_cache_control_stripped_from_replayed_history(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="ok")
    messages = [
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "hi", "cache_control": {"type": "ephemeral"}},
                {"type": "tool_use", "id": "x", "name": "t", "input": {}},
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "x",
                    "content": "r",
                    "cache_control": {"type": "ephemeral"},
                }
            ],
        },
    ]
    await prov.generate(_request(system=None, messages=messages))
    payload = json.dumps(_last_kwargs(fake)["messages"])
    assert "cache_control" not in payload


async def test_string_content_messages_pass_through(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="ok")
    messages = [
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "u2"},
    ]
    await prov.generate(_request(system=None, messages=messages))
    assert _last_kwargs(fake)["messages"] == messages


# ---------------------------------------------------------------------------
# Response translation
# ---------------------------------------------------------------------------


async def test_text_only_response(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="hello world", model="gpt-9", usage=_usage(7, 3))
    resp = await prov.generate(_request())
    assert isinstance(resp, LLMResponse)
    assert resp.content == [{"type": "text", "text": "hello world"}]
    assert resp.stop_reason == "end_turn"
    assert resp.model == "gpt-9"
    assert resp.usage.input_tokens == 7
    assert resp.usage.output_tokens == 3


async def test_tool_calls_response_translated(provider):
    prov, fake = provider
    fake.completions.result = _completion(
        content="thinking",
        tool_calls=[_tool_call("call_1", "search", json.dumps({"q": "x"}))],
        finish_reason="tool_calls",
    )
    resp = await prov.generate(_request())
    assert resp.content == [
        {"type": "text", "text": "thinking"},
        {"type": "tool_use", "id": "call_1", "name": "search", "input": {"q": "x"}},
    ]
    assert resp.stop_reason == "tool_use"


async def test_empty_text_content_omitted(provider):
    prov, fake = provider
    fake.completions.result = _completion(
        content=None,
        tool_calls=[_tool_call("c", "t", "{}")],
        finish_reason="tool_calls",
    )
    resp = await prov.generate(_request())
    assert resp.content == [{"type": "tool_use", "id": "c", "name": "t", "input": {}}]


async def test_invalid_tool_arguments_raise_provider_error(provider):
    prov, fake = provider
    fake.completions.result = _completion(
        tool_calls=[_tool_call("c", "t", "{not valid json")],
        finish_reason="tool_calls",
    )
    with pytest.raises(LLMProviderError) as exc_info:
        await prov.generate(_request())
    assert "not valid json" in str(exc_info.value)


@pytest.mark.parametrize(
    "finish_reason,expected",
    [
        ("stop", "end_turn"),
        ("tool_calls", "tool_use"),
        ("length", "max_tokens"),
        ("content_filter", "content_filter"),
    ],
)
async def test_finish_reason_mapping(provider, finish_reason, expected):
    prov, fake = provider
    fake.completions.result = _completion(content="x", finish_reason=finish_reason)
    resp = await prov.generate(_request())
    assert resp.stop_reason == expected


async def test_usage_without_prompt_tokens_details_defaults_cache_to_zero(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="x", usage=_usage(10, 5, cached=None))
    resp = await prov.generate(_request())
    assert resp.usage.input_tokens == 10
    assert resp.usage.cache_read_input_tokens == 0
    assert resp.usage.cache_creation_input_tokens == 0


async def test_usage_cached_tokens_subtracted_from_input(provider):
    """``prompt_tokens`` is inclusive of cached tokens; MIRA's contract keeps the
    two disjoint (see the Responses provider's equivalent test)."""
    prov, fake = provider
    fake.completions.result = _completion(content="x", usage=_usage(10, 5, cached=6))
    resp = await prov.generate(_request())
    assert resp.usage.input_tokens == 4
    assert resp.usage.cache_read_input_tokens == 6
    assert resp.usage.cache_creation_input_tokens == 0


async def test_usage_cached_exceeding_prompt_clamps_to_zero(provider):
    prov, fake = provider
    fake.completions.result = _completion(content="x", usage=_usage(4, 5, cached=6))
    resp = await prov.generate(_request())
    assert resp.usage.input_tokens == 0


# ---------------------------------------------------------------------------
# Streaming
# ---------------------------------------------------------------------------


async def test_streaming_forwards_then_suppresses_at_tool_call(provider):
    prov, fake = provider
    fake.completions.result = _FakeStream(
        [
            _chunk(content="Let me "),
            _chunk(content="check"),
            _chunk(tool_calls=[_tc_delta(0, id_="c1", name="search", arguments="{")]),
            _chunk(tool_calls=[_tc_delta(0, arguments='"q": 1}')]),
            _chunk(finish_reason="tool_calls"),
            _usage_chunk(11, 4, cached=2),
        ]
    )
    deltas: list[str] = []

    async def on_delta(text):
        deltas.append(text)

    resp = await prov.generate(_request(), on_delta=on_delta)
    assert deltas == ["Let me ", "check"]
    # include_usage must be requested so daily-cap accounting works.
    kwargs = _last_kwargs(fake)
    assert kwargs["stream"] is True
    assert kwargs["stream_options"] == {"include_usage": True}
    # Fragments merged by index; arguments concatenated and parsed.
    assert resp.content == [
        {"type": "text", "text": "Let me check"},
        {"type": "tool_use", "id": "c1", "name": "search", "input": {"q": 1}},
    ]
    assert resp.stop_reason == "tool_use"
    # 11 prompt_tokens inclusive of 2 cached -> 9 uncached (see build_usage).
    assert resp.usage.input_tokens == 9
    assert resp.usage.output_tokens == 4
    assert resp.usage.cache_read_input_tokens == 2


async def test_streaming_text_only(provider):
    prov, fake = provider
    fake.completions.result = _FakeStream(
        [
            _chunk(content="all "),
            _chunk(content="good"),
            _chunk(finish_reason="stop"),
            _usage_chunk(3, 2),
        ]
    )
    deltas: list[str] = []

    async def on_delta(text):
        deltas.append(text)

    resp = await prov.generate(_request(), on_delta=on_delta)
    assert deltas == ["all ", "good"]
    assert resp.content == [{"type": "text", "text": "all good"}]
    assert resp.stop_reason == "end_turn"


async def test_streaming_assembles_multiple_tool_calls_by_index(provider):
    prov, fake = provider
    fake.completions.result = _FakeStream(
        [
            _chunk(tool_calls=[_tc_delta(0, id_="a", name="t1", arguments="{}")]),
            _chunk(tool_calls=[_tc_delta(1, id_="b", name="t2", arguments='{"k":')]),
            _chunk(tool_calls=[_tc_delta(1, arguments=" 2}")]),
            _chunk(finish_reason="tool_calls"),
            _usage_chunk(),
        ]
    )
    resp = await prov.generate(_request(), on_delta=lambda t: _noop())
    tool_blocks = [b for b in resp.content if b["type"] == "tool_use"]
    assert tool_blocks == [
        {"type": "tool_use", "id": "a", "name": "t1", "input": {}},
        {"type": "tool_use", "id": "b", "name": "t2", "input": {"k": 2}},
    ]


async def _noop():
    return None


# ---------------------------------------------------------------------------
# Error wrapping
# ---------------------------------------------------------------------------


def _status_error(status: int, *, err_type: str, message: str, request_id="req_x"):
    req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    body = {"error": {"type": err_type, "message": message, "code": "some_code"}}
    resp = httpx.Response(status, request=req, json=body, headers={"x-request-id": request_id})
    return openai.APIStatusError(message, response=resp, body=body["error"])


async def test_api_status_error_wrapped(provider):
    prov, fake = provider
    fake.completions.error = _status_error(
        429, err_type="rate_limit_error", message="slow down", request_id="req_42"
    )
    with pytest.raises(LLMProviderError) as exc_info:
        await prov.generate(_request())
    err = exc_info.value
    assert err.status_code == 429
    assert err.error_type == "rate_limit_error"
    assert err.request_id == "req_42"
    assert "slow down" in str(err)


async def test_connection_error_wrapped(provider):
    prov, fake = provider
    req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    fake.completions.error = openai.APIConnectionError(request=req)
    with pytest.raises(LLMProviderError):
        await prov.generate(_request())


async def test_streaming_error_wrapped(provider):
    prov, fake = provider
    err = _status_error(500, err_type="server_error", message="boom")
    fake.completions.result = _FakeStream(
        [_chunk(content="par")], error_at=0, error=err
    )
    with pytest.raises(LLMProviderError) as exc_info:
        await prov.generate(_request(), on_delta=lambda t: _noop())
    assert exc_info.value.status_code == 500


# ---------------------------------------------------------------------------
# Round-trip: two-cycle tool conversation out, response back in
# ---------------------------------------------------------------------------


async def test_round_trip_two_cycle_tool_conversation(provider):
    prov, fake = provider
    # A two-cycle tool exchange as the service persists/replays it (internal shape).
    messages = [
        {"role": "user", "content": "start"},
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "t1", "name": "f", "input": {"n": 1}}],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "r1"}],
        },
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "t2", "name": "f", "input": {"n": 2}}],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "t2", "content": "r2"}],
        },
    ]
    fake.completions.result = _completion(
        content="final answer", finish_reason="stop", usage=_usage()
    )
    resp = await prov.generate(_request(system="S", messages=messages))

    out = _last_kwargs(fake)["messages"]
    roles = [m["role"] for m in out]
    assert roles == ["system", "user", "assistant", "tool", "assistant", "tool"]
    assert out[3] == {"role": "tool", "tool_call_id": "t1", "content": "r1"}
    assert out[5] == {"role": "tool", "tool_call_id": "t2", "content": "r2"}

    # The translated response re-enters the internal (persisted) shape unchanged.
    assert resp.content == [{"type": "text", "text": "final answer"}]
    # A tool_use response would persist as {"type":"tool_use","id","name","input"}.
    fake.completions.result = _completion(
        tool_calls=[_tool_call("t3", "f", json.dumps({"n": 3}))],
        finish_reason="tool_calls",
    )
    resp2 = await prov.generate(_request(system="S", messages=messages))
    assert resp2.content == [
        {"type": "tool_use", "id": "t3", "name": "f", "input": {"n": 3}}
    ]


# ---------------------------------------------------------------------------
# Registry / configuration
# ---------------------------------------------------------------------------


def test_registered_as_builtin():
    from mira.llm.registry import get_default_registry

    registry = get_default_registry()
    assert registry.is_registered("openai")
    assert registry._classes["openai"] is OpenAIProvider


def test_is_configured_reflects_base_url(monkeypatch):
    # A local server is defined by its URL, so configuration keys off
    # LOCAL_LLM_BASE_URL (not the key — local servers usually ignore it). This
    # keeps the provider "configured" only when actually set up, so it doesn't
    # collide with the Responses provider's OPENAI_API_KEY.
    monkeypatch.delenv("LOCAL_LLM_BASE_URL", raising=False)
    assert OpenAIProvider.is_configured() is False
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "http://localhost:11434/v1")
    assert OpenAIProvider.is_configured() is True


def test_create_reads_env(monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("LOCAL_LLM_MODEL", "qwen3:8b")
    monkeypatch.delenv("LOCAL_LLM_API_KEY", raising=False)
    prov = OpenAIProvider.create()
    # LOCAL_LLM_MODEL is an exact-model pin that overrides every quality tier.
    assert prov.model_for_tier("balanced") == "qwen3:8b"
    assert prov.model_for_tier("fast") == "qwen3:8b"


def test_no_hardcoded_model_tiers():
    # No gpt-5.6 tier map: a local server serves one model, named via
    # LOCAL_LLM_MODEL. Every tier resolves to default_model.
    assert OpenAIProvider.MODEL_TIERS == {}
    default = OpenAIProvider.default_model
    assert OpenAIProvider.tier_models() == {
        "fast": default,
        "balanced": default,
        "best": default,
    }
