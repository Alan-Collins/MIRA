"""Translation behavior of ``OpenAIResponsesProvider`` against a fake SDK.

Pins the internal (Anthropic-shaped) ⇄ OpenAI **Responses** translation in both
directions: system → ``instructions``, messages → typed ``input`` items
(``function_call`` / ``function_call_output`` with ``call_id`` linkage), tools →
the flat internally-tagged function shape, ``output_config`` → ``text.format``,
``store:false`` and the absence of hosted tools, response/usage/stop-reason
translation, reasoning-effort mapping, streaming typed-event handling, and
SDK-error wrapping.

Per repo convention the fakes are small hand-built ``SimpleNamespace`` factories.
"""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

import httpx
import openai
import pytest

from mira.llm.base import LLMProviderError, LLMRequest, LLMResponse
from mira.llm.providers.openai_responses import OpenAIResponsesProvider


# ---------------------------------------------------------------------------
# Fake AsyncOpenAI (records responses.create() kwargs, returns canned objects)
# ---------------------------------------------------------------------------


class _FakeResponses:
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
        self.responses = _FakeResponses()


class _FakeStream:
    def __init__(self, events, *, error_at=None, error=None) -> None:
        self._events = events
        self._error_at = error_at
        self._error = error

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for i, event in enumerate(self._events):
            if self._error_at is not None and i == self._error_at:
                raise self._error
            yield event


# ---- Canned response factories --------------------------------------------


def _usage(input_=10, output=5, cached=None, reasoning=None, cache_write=None):
    in_details = (
        NS(cached_tokens=cached, cache_write_tokens=cache_write)
        if cached is not None or cache_write is not None
        else None
    )
    out_details = NS(reasoning_tokens=reasoning) if reasoning is not None else None
    return NS(
        input_tokens=input_,
        output_tokens=output,
        input_tokens_details=in_details,
        output_tokens_details=out_details,
    )


def _message_item(text):
    return NS(type="message", content=[NS(type="output_text", text=text)])


def _function_call_item(call_id, name, arguments):
    return NS(type="function_call", call_id=call_id, name=name, arguments=arguments)


def _reasoning_item():
    return NS(type="reasoning", summary=[], content=[])


def _response(*, output=None, status="completed", incomplete_reason=None,
             usage=None, model="gpt-test"):
    incomplete = NS(reason=incomplete_reason) if incomplete_reason is not None else None
    return NS(
        output=output or [],
        status=status,
        incomplete_details=incomplete,
        usage=usage if usage is not None else _usage(),
        model=model,
    )


# ---- Streaming event factories --------------------------------------------


def _text_delta(delta):
    return NS(type="response.output_text.delta", delta=delta)


def _item_added(item):
    return NS(type="response.output_item.added", item=item)


def _completed(response):
    return NS(type="response.completed", response=response)


def _incomplete(response):
    return NS(type="response.incomplete", response=response)


def _failed(message, code=None):
    return NS(type="response.failed", response=NS(error=NS(message=message, code=code)))


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def provider():
    prov = OpenAIResponsesProvider(api_key="test-key")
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
    return fake.responses.calls[-1]


# ---------------------------------------------------------------------------
# Request translation — system / token param / store / basics
# ---------------------------------------------------------------------------


async def test_system_becomes_instructions(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(system="be nice"))
    kwargs = _last_kwargs(fake)
    assert kwargs["instructions"] == "be nice"
    # System must NOT be smuggled into input as a message.
    assert all(not (isinstance(i, dict) and i.get("role") == "system") for i in kwargs["input"])


async def test_system_block_list_flattened_into_instructions(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    system = [
        {"type": "text", "text": "part one"},
        {"type": "text", "text": "part two", "cache_control": {"type": "ephemeral"}},
    ]
    await prov.generate(_request(system=system))
    instr = _last_kwargs(fake)["instructions"]
    assert "part one" in instr and "part two" in instr
    assert "cache_control" not in instr


async def test_system_none_omits_instructions(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(system=None))
    assert "instructions" not in _last_kwargs(fake)


async def test_uses_max_output_tokens(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(max_tokens=1234))
    kwargs = _last_kwargs(fake)
    assert kwargs["max_output_tokens"] == 1234
    assert "max_tokens" not in kwargs
    assert "max_completion_tokens" not in kwargs


async def test_store_is_false(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request())
    assert _last_kwargs(fake)["store"] is False


async def test_truncation_auto_is_requested(provider):
    """A long transcript must degrade by dropping middle context, not 400."""
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request())
    assert _last_kwargs(fake)["truncation"] == "auto"


async def test_conv_id_becomes_prompt_cache_key(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(conv_id="office_hours-7-0"))
    assert _last_kwargs(fake)["prompt_cache_key"] == "office_hours-7-0"


async def test_user_id_becomes_safety_identifier(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(user_id=42))
    # Stable, non-reversible per-user handle — never the raw username.
    assert _last_kwargs(fake)["safety_identifier"] == "mira-user-42"


async def test_cache_key_and_identifier_omitted_when_absent(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request())
    kwargs = _last_kwargs(fake)
    assert "prompt_cache_key" not in kwargs
    assert "safety_identifier" not in kwargs


async def test_no_hosted_tools_or_previous_response_id(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request())
    kwargs = _last_kwargs(fake)
    assert "previous_response_id" not in kwargs
    # No tools key at all when the request carries none (so no web_search etc.).
    assert "tools" not in kwargs


async def test_no_cache_control_outbound(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(cache=True))
    payload = json.dumps(_last_kwargs(fake), default=str)
    assert "cache_control" not in payload


# ---------------------------------------------------------------------------
# Request translation — reasoning effort
# ---------------------------------------------------------------------------


async def test_reasoning_effort_mapped_when_set(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(reasoning_effort="low"))
    assert _last_kwargs(fake)["reasoning"] == {"effort": "low"}


async def test_reasoning_omitted_when_none(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(reasoning_effort=None))
    assert "reasoning" not in _last_kwargs(fake)


async def test_reasoning_effort_works_alongside_tools(provider):
    # The whole point of Responses: tools AND reasoning together (unlike CC,
    # which must force reasoning off to send tools).
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    tools = [{"name": "t", "description": "d", "input_schema": {"type": "object"}}]
    await prov.generate(_request(tools=tools, reasoning_effort="medium"))
    kwargs = _last_kwargs(fake)
    assert kwargs["reasoning"] == {"effort": "medium"}
    assert kwargs["tools"][0]["type"] == "function"


# ---------------------------------------------------------------------------
# Request translation — tools / text.format
# ---------------------------------------------------------------------------


async def test_tools_mapped_to_flat_function_shape(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    tools = [{"name": "lookup", "description": "find it", "input_schema": {"type": "object"}}]
    await prov.generate(_request(tools=tools))
    assert _last_kwargs(fake)["tools"] == [
        {
            "type": "function",
            "name": "lookup",
            "description": "find it",
            "parameters": {"type": "object"},
            "strict": False,
        }
    ]


async def test_tools_omitted_when_none(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(tools=None))
    assert "tools" not in _last_kwargs(fake)


async def test_output_config_mapped_to_text_format(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("{}")])
    schema = {"type": "object", "properties": {"x": {"type": "string"}}}
    await prov.generate(
        _request(output_config={"format": {"type": "json_schema", "schema": schema}})
    )
    assert _last_kwargs(fake)["text"] == {
        "format": {
            "type": "json_schema",
            "name": "response",
            "schema": schema,
            "strict": False,
        }
    }


async def test_text_format_omitted_when_no_output_config(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request())
    assert "text" not in _last_kwargs(fake)


# ---------------------------------------------------------------------------
# Request translation — messages / tool cycles as input items
# ---------------------------------------------------------------------------


async def test_string_content_messages_pass_through(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("ok")])
    messages = [
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "u2"},
    ]
    await prov.generate(_request(system=None, messages=messages))
    assert _last_kwargs(fake)["input"] == messages


async def test_assistant_tool_use_becomes_function_call_item(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("ok")])
    messages = [
        {"role": "user", "content": "do it"},
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "Let me check"},
                {"type": "tool_use", "id": "call_1", "name": "search", "input": {"q": "cats"}},
            ],
        },
    ]
    await prov.generate(_request(messages=messages))
    inp = _last_kwargs(fake)["input"]
    # user message, then assistant preamble text, then function_call item.
    assert inp[0] == {"role": "user", "content": "do it"}
    assert inp[1] == {"role": "assistant", "content": "Let me check"}
    assert inp[2] == {
        "type": "function_call",
        "call_id": "call_1",
        "name": "search",
        "arguments": json.dumps({"q": "cats"}),
    }


async def test_tool_results_become_function_call_output_items(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("done")])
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
    inp = _last_kwargs(fake)["input"]
    # two function_call items, then two function_call_output items, then user text.
    assert inp[0]["type"] == "function_call" and inp[0]["call_id"] == "a"
    assert inp[1]["type"] == "function_call" and inp[1]["call_id"] == "b"
    assert inp[2] == {"type": "function_call_output", "call_id": "a", "output": "res-a"}
    assert inp[3] == {"type": "function_call_output", "call_id": "b", "output": "res-b"}
    assert inp[4] == {"role": "user", "content": "now continue"}


async def test_cache_control_stripped_from_replayed_history(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("ok")])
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
    payload = json.dumps(_last_kwargs(fake)["input"])
    assert "cache_control" not in payload


# ---------------------------------------------------------------------------
# Response translation
# ---------------------------------------------------------------------------


async def test_text_only_response(provider):
    prov, fake = provider
    fake.responses.result = _response(
        output=[_message_item("hello world")], model="gpt-9", usage=_usage(7, 3)
    )
    resp = await prov.generate(_request())
    assert isinstance(resp, LLMResponse)
    assert resp.content == [{"type": "text", "text": "hello world"}]
    assert resp.stop_reason == "end_turn"
    assert resp.model == "gpt-9"
    assert resp.usage.input_tokens == 7
    assert resp.usage.output_tokens == 3


async def test_reasoning_item_discarded(provider):
    prov, fake = provider
    fake.responses.result = _response(
        output=[_reasoning_item(), _message_item("answer")]
    )
    resp = await prov.generate(_request())
    assert resp.content == [{"type": "text", "text": "answer"}]


async def test_function_call_response_translated(provider):
    prov, fake = provider
    fake.responses.result = _response(
        output=[
            _message_item("thinking"),
            _function_call_item("call_1", "search", json.dumps({"q": "x"})),
        ]
    )
    resp = await prov.generate(_request())
    assert resp.content == [
        {"type": "text", "text": "thinking"},
        {"type": "tool_use", "id": "call_1", "name": "search", "input": {"q": "x"}},
    ]
    assert resp.stop_reason == "tool_use"


async def test_call_id_used_as_tool_use_id(provider):
    # The call_id (not the item id) must be surfaced as tool_use.id so the
    # matching function_call_output links correctly on replay.
    prov, fake = provider
    item = _function_call_item("call_abc", "t", "{}")
    item.id = "fc_internal_id"  # item id must be ignored
    fake.responses.result = _response(output=[item])
    resp = await prov.generate(_request())
    assert resp.content == [{"type": "tool_use", "id": "call_abc", "name": "t", "input": {}}]


async def test_incomplete_max_output_tokens_maps_to_max_tokens(provider):
    prov, fake = provider
    fake.responses.result = _response(
        output=[_message_item("cut of")],
        status="incomplete",
        incomplete_reason="max_output_tokens",
    )
    resp = await prov.generate(_request())
    assert resp.stop_reason == "max_tokens"


async def test_incomplete_content_filter_not_max_tokens(provider):
    prov, fake = provider
    fake.responses.result = _response(
        output=[_message_item("x")],
        status="incomplete",
        incomplete_reason="content_filter",
    )
    resp = await prov.generate(_request())
    assert resp.stop_reason == "end_turn"


async def test_invalid_tool_arguments_raise_provider_error(provider):
    prov, fake = provider
    fake.responses.result = _response(
        output=[_function_call_item("c", "t", "{not valid json")]
    )
    with pytest.raises(LLMProviderError) as exc_info:
        await prov.generate(_request())
    assert "not valid json" in str(exc_info.value)


async def test_usage_cached_tokens_subtracted_from_input(provider):
    """OpenAI's ``input_tokens`` is inclusive of cached tokens; MIRA's contract
    is Anthropic's, where the two are disjoint. The cached half must be removed
    from ``input_tokens`` or the daily cap and spend estimate count it twice."""
    prov, fake = provider
    fake.responses.result = _response(
        output=[_message_item("x")], usage=_usage(10, 5, cached=6, reasoning=2)
    )
    resp = await prov.generate(_request())
    assert resp.usage.input_tokens == 4
    assert resp.usage.output_tokens == 5
    assert resp.usage.cache_read_input_tokens == 6
    assert resp.usage.cache_creation_input_tokens == 0


async def test_usage_cache_write_tokens_reported(provider):
    """On gpt-5.6 and later, Azure Standard bills cache *writes* and reports them
    as ``input_tokens_details.cache_write_tokens``. They are a subset of the
    inclusive input total, exactly like cached tokens, so they must be subtracted
    out and reported on their own field — otherwise a billable write is priced at
    the full input rate and is invisible in spend reporting."""
    prov, fake = provider
    fake.responses.result = _response(
        output=[_message_item("x")], usage=_usage(10, 5, cached=4, cache_write=3)
    )
    resp = await prov.generate(_request())
    assert resp.usage.input_tokens == 3
    assert resp.usage.cache_read_input_tokens == 4
    assert resp.usage.cache_creation_input_tokens == 3


async def test_usage_cache_write_absent_defaults_zero(provider):
    """A deployment that reports no write figure (PTU-M, pre-5.6) still maps."""
    prov, fake = provider
    fake.responses.result = _response(
        output=[_message_item("x")], usage=_usage(10, 5, cached=4)
    )
    resp = await prov.generate(_request())
    assert resp.usage.cache_creation_input_tokens == 0
    assert resp.usage.input_tokens == 6


async def test_usage_cache_fields_exceeding_input_clamp_to_zero(provider):
    prov, fake = provider
    fake.responses.result = _response(
        output=[_message_item("x")], usage=_usage(4, 5, cached=3, cache_write=3)
    )
    resp = await prov.generate(_request())
    assert resp.usage.input_tokens == 0


async def test_usage_reasoning_tokens_reported(provider):
    prov, fake = provider
    fake.responses.result = _response(
        output=[_message_item("x")], usage=_usage(10, 5, cached=6, reasoning=2)
    )
    resp = await prov.generate(_request())
    assert resp.usage.reasoning_tokens == 2


async def test_usage_reasoning_tokens_default_zero(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("x")], usage=_usage(10, 5))
    resp = await prov.generate(_request())
    assert resp.usage.reasoning_tokens == 0


async def test_usage_cached_exceeding_input_clamps_to_zero(provider):
    """Defensive: a malformed usage payload must never yield negative input."""
    prov, fake = provider
    fake.responses.result = _response(
        output=[_message_item("x")], usage=_usage(4, 5, cached=6)
    )
    resp = await prov.generate(_request())
    assert resp.usage.input_tokens == 0
    assert resp.usage.cache_read_input_tokens == 6


async def test_usage_without_details_defaults_cache_zero(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("x")], usage=_usage(10, 5))
    resp = await prov.generate(_request())
    assert resp.usage.cache_read_input_tokens == 0
    assert resp.usage.input_tokens == 10


# ---------------------------------------------------------------------------
# Streaming
# ---------------------------------------------------------------------------


async def test_streaming_forwards_text_then_returns_full(provider):
    prov, fake = provider
    final = _response(output=[_message_item("all good")], usage=_usage(3, 2))
    fake.responses.result = _FakeStream(
        [_text_delta("all "), _text_delta("good"), _completed(final)]
    )
    deltas: list[str] = []

    async def on_delta(text):
        deltas.append(text)

    resp = await prov.generate(_request(), on_delta=on_delta)
    assert deltas == ["all ", "good"]
    assert _last_kwargs(fake)["stream"] is True
    assert resp.content == [{"type": "text", "text": "all good"}]
    assert resp.stop_reason == "end_turn"
    assert resp.usage.input_tokens == 3


async def test_streaming_suppresses_deltas_after_tool_call_begins(provider):
    prov, fake = provider
    final = _response(
        output=[
            _message_item("Let me check"),
            _function_call_item("c1", "search", json.dumps({"q": 1})),
        ]
    )
    fc_item = _function_call_item("c1", "search", "")
    fake.responses.result = _FakeStream(
        [
            _text_delta("Let me "),
            _text_delta("check"),
            _item_added(fc_item),
            _text_delta("leaked tool reasoning"),
            _completed(final),
        ]
    )
    deltas: list[str] = []

    async def on_delta(text):
        deltas.append(text)

    resp = await prov.generate(_request(), on_delta=on_delta)
    # Text after the tool call must not be forwarded to the user.
    assert deltas == ["Let me ", "check"]
    assert resp.content == [
        {"type": "text", "text": "Let me check"},
        {"type": "tool_use", "id": "c1", "name": "search", "input": {"q": 1}},
    ]
    assert resp.stop_reason == "tool_use"


async def test_streaming_incomplete_terminal_event(provider):
    prov, fake = provider
    final = _response(
        output=[_message_item("partial")],
        status="incomplete",
        incomplete_reason="max_output_tokens",
    )
    fake.responses.result = _FakeStream([_text_delta("partial"), _incomplete(final)])
    resp = await prov.generate(_request(), on_delta=lambda t: _noop())
    assert resp.stop_reason == "max_tokens"


async def test_streaming_failed_event_raises(provider):
    prov, fake = provider
    fake.responses.result = _FakeStream([_text_delta("x"), _failed("boom", code="server_error")])
    with pytest.raises(LLMProviderError) as exc_info:
        await prov.generate(_request(), on_delta=lambda t: _noop())
    assert "boom" in str(exc_info.value)


async def _noop():
    return None


# ---------------------------------------------------------------------------
# Error wrapping
# ---------------------------------------------------------------------------


def _status_error(status: int, *, err_type: str, message: str, request_id="req_x"):
    req = httpx.Request("POST", "https://api.openai.com/v1/responses")
    body = {"error": {"type": err_type, "message": message, "code": "some_code"}}
    resp = httpx.Response(status, request=req, json=body, headers={"x-request-id": request_id})
    return openai.APIStatusError(message, response=resp, body=body["error"])


async def test_api_status_error_wrapped(provider):
    prov, fake = provider
    fake.responses.error = _status_error(
        429, err_type="rate_limit_error", message="slow down", request_id="req_42"
    )
    with pytest.raises(LLMProviderError) as exc_info:
        await prov.generate(_request())
    err = exc_info.value
    assert err.status_code == 429
    assert err.error_type == "rate_limit_error"
    assert err.request_id == "req_42"
    assert "slow down" in str(err)


async def test_streaming_error_wrapped(provider):
    prov, fake = provider
    err = _status_error(500, err_type="server_error", message="boom")
    fake.responses.result = _FakeStream([_text_delta("par")], error_at=0, error=err)
    with pytest.raises(LLMProviderError) as exc_info:
        await prov.generate(_request(), on_delta=lambda t: _noop())
    assert exc_info.value.status_code == 500


# ---------------------------------------------------------------------------
# Registry / configuration
# ---------------------------------------------------------------------------


def test_registered_as_builtin():
    from mira.llm.registry import get_default_registry

    registry = get_default_registry()
    assert registry.is_registered("openai_responses")
    assert registry._classes["openai_responses"] is OpenAIResponsesProvider


def test_is_configured_reflects_env(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert OpenAIResponsesProvider.is_configured() is False
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert OpenAIResponsesProvider.is_configured() is True


def test_create_reads_env(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("MIRA_OPENAI_MODEL", "gpt-custom")
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    prov = OpenAIResponsesProvider.create()
    assert prov.model_for_tier("balanced") == "gpt-custom"
    assert prov.model_for_tier("fast") == "gpt-custom"


def test_model_tiers_match_current_generation():
    assert OpenAIResponsesProvider.tier_models() == {
        "fast": "gpt-5.6-luna",
        "balanced": "gpt-5.6-terra",
        "best": "gpt-5.6-sol",
    }


# ---------------------------------------------------------------------------
# Prompt cache breakpoints
#
# Azure Standard / OpenAI gpt-5.6+ cache at *breakpoints*, not by longest common
# prefix. The default implicit mode puts one on the latest message — which MIRA
# can never reproduce, because the last user turn carries the volatile
# ``<session_context>`` block that is rebuilt every turn. An explicit breakpoint
# on the last *stable* user message is the fix: everything up to it is replayed
# byte-identically next turn, so the entry is re-matchable and the transcript
# caches incrementally. Mirrors ``anthropic._messages_with_cache``.
# ---------------------------------------------------------------------------


def _conversation(turns: int) -> list[dict]:
    """``turns`` full exchanges plus a trailing (volatile) user message."""
    msgs: list[dict] = []
    for i in range(turns):
        msgs.append({"role": "user", "content": f"q{i}"})
        msgs.append({"role": "assistant", "content": f"a{i}"})
    msgs.append({"role": "user", "content": "<session_context>…</session_context> q-last"})
    return msgs


def _breakpointed(kwargs: dict) -> list[tuple[int, str]]:
    """(index, text) of every input item carrying an explicit breakpoint."""
    found = []
    for i, item in enumerate(kwargs["input"]):
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if isinstance(block, dict) and "prompt_cache_breakpoint" in block:
                assert block["prompt_cache_breakpoint"] == {"mode": "explicit"}
                found.append((i, block.get("text")))
    return found


async def test_cache_breakpoint_placed_on_last_stable_user_message(provider):
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(cache=True, messages=_conversation(3)))
    marks = _breakpointed(_last_kwargs(fake))
    assert len(marks) == 1
    # q0 a0 q1 a1 q2 a2 q-last -> the last stable *user* item is q2 (index 4).
    assert marks[0] == (4, "q2")


async def test_cache_breakpoint_never_on_the_volatile_final_message(provider):
    """The final turn carries per-request context, so a breakpoint there writes
    an entry the next turn cannot match — the bug this whole change fixes."""
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(cache=True, messages=_conversation(3)))
    kwargs = _last_kwargs(fake)
    marks = _breakpointed(kwargs)
    assert all(i < len(kwargs["input"]) - 1 for i, _ in marks)


async def test_cache_breakpoint_absent_when_cache_not_requested(provider):
    """Pipeline workers (summarizer, screener) pass cache=False and share no
    prefix; a breakpoint there would only incur cache-write charges."""
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(cache=False, messages=_conversation(3)))
    assert _breakpointed(_last_kwargs(fake)) == []


async def test_cache_breakpoint_skipped_when_no_stable_user_turn(provider):
    """One message is the whole conversation: nothing stable precedes it."""
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(cache=True))
    assert _breakpointed(_last_kwargs(fake)) == []


async def test_cache_breakpoint_walks_back_past_tool_items(provider):
    """A tool cycle expands one MIRA message into ``function_call`` /
    ``function_call_output`` items, which carry no content blocks and cannot hold
    a breakpoint. Placement walks back to the nearest user *message* item."""
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    messages = [
        {"role": "user", "content": "q0"},
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "c1", "name": "t", "input": {}}],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "c1", "content": "ok"}
            ],
        },
        {"role": "assistant", "content": "a0"},
        {"role": "user", "content": "<session_context>…</session_context> q-last"},
    ]
    await prov.generate(_request(cache=True, messages=messages))
    marks = _breakpointed(_last_kwargs(fake))
    assert len(marks) == 1
    assert marks[0][1] == "q0"


async def test_cache_breakpoint_item_keeps_its_text(provider):
    """Marking converts string content to a typed ``input_text`` block; the text
    the model sees must be unchanged, or the breakpoint alters the prompt."""
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(cache=True, messages=_conversation(2)))
    item = _last_kwargs(fake)["input"][2]
    assert item["role"] == "user"
    assert item["content"] == [
        {
            "type": "input_text",
            "text": "q1",
            "prompt_cache_breakpoint": {"mode": "explicit"},
        }
    ]


async def test_cache_breakpoints_disabled_by_env(monkeypatch, provider):
    """Escape hatch: models before the gpt-5.6 family reject the parameter with
    a 400, so a deployment pinned to an older model can switch it off."""
    monkeypatch.setenv("MIRA_OPENAI_CACHE_BREAKPOINTS", "0")
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    await prov.generate(_request(cache=True, messages=_conversation(3)))
    assert _breakpointed(_last_kwargs(fake)) == []


async def test_cache_breakpoint_stays_stable_mid_tool_loop(provider):
    """Inside the tool-use loop the volatile turn is no longer the last item —
    ``function_call`` / ``function_call_output`` items follow it. The anchor must
    still land before it, or the turn writes an entry nothing can ever match."""
    prov, fake = provider
    fake.responses.result = _response(output=[_message_item("hi")])
    messages = [
        {"role": "user", "content": "q0"},
        {"role": "assistant", "content": "a0"},
        {"role": "user", "content": "<session_context>…</session_context> q-last"},
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "c1", "name": "t", "input": {}}],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "c1", "content": "ok"}
            ],
        },
    ]
    await prov.generate(_request(cache=True, messages=messages))
    marks = _breakpointed(_last_kwargs(fake))
    assert len(marks) == 1
    assert marks[0][1] == "q0"
