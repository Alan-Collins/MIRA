"""Tests for AnthropicClient — output_config pass-through, no prefill."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import anthropic
import httpx
import pytest

from mira.llm.anthropic_client import (
    AnthropicClient,
    MaxTokensExceededError,
    _messages_with_cache,
    _system_with_cache,
)


def _make_mock_response(text: str) -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = text
    response = MagicMock()
    response.content = [block]
    return response


@pytest.fixture
def client():
    with patch("mira.llm.anthropic_client.AsyncAnthropic") as MockAnthropic:
        mock_api = MockAnthropic.return_value
        mock_api.messages.create = AsyncMock()
        yield AnthropicClient(api_key="test-key", model="claude-test"), mock_api


async def test_complete_returns_text(client):
    svc, mock_api = client
    mock_api.messages.create.return_value = _make_mock_response('{"response_message": "hi"}')

    result = await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
    )

    assert result == '{"response_message": "hi"}'


async def test_complete_passes_output_config_to_api(client):
    svc, mock_api = client
    mock_api.messages.create.return_value = _make_mock_response("{}")

    output_config = {"format": {"type": "json_schema", "schema": {"type": "object"}}}
    await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
        output_config=output_config,
    )

    call_kwargs = mock_api.messages.create.call_args.kwargs
    assert call_kwargs["output_config"] == output_config


async def test_complete_omits_output_config_when_none(client):
    svc, mock_api = client
    mock_api.messages.create.return_value = _make_mock_response("plain text")

    await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
    )

    call_kwargs = mock_api.messages.create.call_args.kwargs
    assert "output_config" not in call_kwargs


async def test_complete_does_not_accept_prefill():
    """prefill parameter must have been removed from the signature."""
    import inspect
    sig = inspect.signature(AnthropicClient.complete)
    assert "prefill" not in sig.parameters


# ---------------------------------------------------------------------------
# complete_with_tools
# ---------------------------------------------------------------------------


def _make_tool_use_response(
    tool_use_id: str, tool_name: str, tool_input: dict, text: str = ""
) -> MagicMock:
    tool_block = MagicMock()
    tool_block.type = "tool_use"
    tool_block.id = tool_use_id
    tool_block.name = tool_name
    tool_block.input = tool_input
    content = []
    if text:
        text_block = MagicMock()
        text_block.type = "text"
        text_block.text = text
        content.append(text_block)
    content.append(tool_block)
    response = MagicMock()
    response.content = content
    return response


async def test_complete_with_tools_returns_text_when_no_tool_called(client):
    svc, mock_api = client
    mock_api.messages.create.return_value = _make_mock_response("Here is my answer.")

    result = await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "help"}],
        tools=[{"name": "do_thing", "description": "does thing", "input_schema": {}}],
        tool_executor=AsyncMock(return_value="unused"),
    )

    assert result == "Here is my answer."
    assert mock_api.messages.create.call_count == 1


async def test_complete_with_tools_loops_until_text_response(client):
    svc, mock_api = client
    tool_response = _make_tool_use_response("tu-1", "create_exercise", {"kind": "ta_office_hours", "title": "Test"})
    text_response = _make_mock_response("Exercise created! You can find it in your list.")
    mock_api.messages.create.side_effect = [tool_response, text_response]

    tool_executor = AsyncMock(return_value="Exercise created with ID 42.")

    result = await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "make me an exercise"}],
        tools=[{"name": "create_exercise", "description": "creates exercise", "input_schema": {}}],
        tool_executor=tool_executor,
    )

    assert result == "Exercise created! You can find it in your list."
    assert mock_api.messages.create.call_count == 2
    tool_executor.assert_called_once_with("create_exercise", {"kind": "ta_office_hours", "title": "Test"})


async def test_complete_with_tools_passes_tool_result_back_to_api(client):
    svc, mock_api = client
    tool_response = _make_tool_use_response("tu-1", "create_exercise", {"title": "Recursion"})
    text_response = _make_mock_response("Done!")
    mock_api.messages.create.side_effect = [tool_response, text_response]
    tool_executor = AsyncMock(return_value="Exercise created with ID 7.")

    await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools=[],
        tool_executor=tool_executor,
    )

    # Second call should have messages containing the tool_result
    second_call_msgs = mock_api.messages.create.call_args_list[1].kwargs["messages"]
    user_turn_with_result = second_call_msgs[-1]
    assert user_turn_with_result["role"] == "user"
    tool_result_content = user_turn_with_result["content"]
    assert any(
        item.get("type") == "tool_result" and item.get("tool_use_id") == "tu-1"
        for item in tool_result_content
    )


# ---------------------------------------------------------------------------
# MaxTokensExceededError
# ---------------------------------------------------------------------------


def _make_truncated_response(text: str) -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = text
    response = MagicMock()
    response.content = [block]
    response.stop_reason = "max_tokens"
    return response


async def test_complete_raises_max_tokens_exceeded_when_truncated(client):
    """complete() raises MaxTokensExceededError when stop_reason is max_tokens."""
    svc, mock_api = client
    mock_api.messages.create.return_value = _make_truncated_response('{"response_message": "truncat')

    with pytest.raises(MaxTokensExceededError) as exc_info:
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
        )

    assert exc_info.value.partial_text == '{"response_message": "truncat'


async def test_complete_with_tools_raises_max_tokens_on_final_response(client):
    """complete_with_tools() raises MaxTokensExceededError when the final text response is truncated."""
    svc, mock_api = client
    mock_api.messages.create.return_value = _make_truncated_response("This answer is cut")

    with pytest.raises(MaxTokensExceededError) as exc_info:
        await svc.complete_with_tools(
            system="sys",
            messages=[{"role": "user", "content": "help"}],
            tools=[],
            tool_executor=AsyncMock(return_value="unused"),
        )

    assert exc_info.value.partial_text == "This answer is cut"


async def test_complete_does_not_raise_when_stop_reason_is_end_turn(client):
    """complete() returns normally when stop_reason is end_turn."""
    svc, mock_api = client
    response = _make_mock_response("full response")
    response.stop_reason = "end_turn"
    mock_api.messages.create.return_value = response

    result = await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
    )

    assert result == "full response"


# ---------------------------------------------------------------------------
# label logging
# ---------------------------------------------------------------------------


async def test_complete_logs_call_with_label(caplog):
    fake_repo = AsyncMock()
    fake_repo.increment_usage = AsyncMock()
    fake_repo.get_usage = AsyncMock(return_value=(0, 0))
    fake_repo.get_effective_input_usage = AsyncMock(return_value=(0, 0))

    fake_response = MagicMock()
    fake_response.content = [MagicMock(type="text", text="hello")]
    fake_response.model = "claude-test"
    fake_response.usage.input_tokens = 10
    fake_response.usage.output_tokens = 5
    fake_response.usage.cache_read_input_tokens = 3
    fake_response.usage.cache_creation_input_tokens = 0

    fake_anthropic = MagicMock()
    fake_anthropic.messages.create = AsyncMock(return_value=fake_response)

    client = AnthropicClient.__new__(AnthropicClient)
    client._client = fake_anthropic
    client._model = "claude-test"
    client._max_tokens = 8096
    client._usage_repo = fake_repo
    client._config_repo = None

    with caplog.at_level(logging.INFO, logger="mira.llm.anthropic_client"):
        await client.complete(system="sys", messages=[], user_id=42, label="test_label")

    assert any("test_label" in r.message for r in caplog.records)


async def test_complete_logs_anthropic_status_error_context(client, caplog):
    svc, mock_api = client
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
        "Error code: 500",
        response=response,
        body=response.json(),
    )

    with caplog.at_level(logging.ERROR, logger="mira.llm.anthropic_client"):
        with pytest.raises(anthropic.InternalServerError):
            await svc.complete(
                system="sys",
                messages=[{"role": "user", "content": "hello"}],
                cache=True,
                user_id=42,
                label="student",
            )

    message = next(
        r.message for r in caplog.records
        if "Anthropic API request failed" in r.message
    )
    assert "status=500" in message
    assert "request_id=req_test_123" in message
    assert "error_type=api_error" in message
    assert "error_message=Internal server error" in message
    assert "label=student" in message
    assert "user_id=42" in message
    assert "cache=True" in message
    assert "messages=1" in message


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
    def __init__(self, events, final_message, error_at: int | None = None, error=None):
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
    def __init__(self, events, final_message, error_at: int | None = None, error=None):
        self._stream = _FakeStream(events, final_message, error_at=error_at, error=error)

    async def __aenter__(self):
        return self._stream

    async def __aexit__(self, *args):
        return False


class _DeltaRecorder:
    def __init__(self) -> None:
        self.deltas: list[str] = []
        self.preambles: list[str] = []

    async def on_delta(self, text: str) -> None:
        self.deltas.append(text)

    async def on_preamble(self, text: str) -> None:
        self.preambles.append(text)


async def test_complete_streams_deltas_in_order(client):
    svc, mock_api = client
    final = _make_mock_response("Hello there")
    final.stop_reason = "end_turn"
    mock_api.messages.stream = MagicMock(
        return_value=_FakeStreamManager(
            [_text_delta_event("Hello"), _text_delta_event(" there")], final
        )
    )
    rec = _DeltaRecorder()

    result = await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
        on_delta=rec.on_delta,
    )

    assert rec.deltas == ["Hello", " there"]
    assert result == "Hello there"
    mock_api.messages.create.assert_not_called()


async def test_complete_streaming_raises_max_tokens_after_stream_end(client):
    """All deltas are delivered first; MaxTokensExceededError uses the final stop_reason."""
    svc, mock_api = client
    final = _make_truncated_response("cut of")
    mock_api.messages.stream = MagicMock(
        return_value=_FakeStreamManager(
            [_text_delta_event("cut"), _text_delta_event(" of")], final
        )
    )
    rec = _DeltaRecorder()

    with pytest.raises(MaxTokensExceededError) as exc_info:
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            on_delta=rec.on_delta,
        )

    assert rec.deltas == ["cut", " of"]
    assert exc_info.value.partial_text == "cut of"


async def test_complete_streaming_logs_and_reraises_mid_stream_api_error(client, caplog):
    svc, mock_api = client
    response = httpx.Response(
        529,
        json={"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}},
        request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"),
    )
    error = anthropic.APIStatusError("overloaded", response=response, body=response.json())
    final = _make_mock_response("never reached")
    mock_api.messages.stream = MagicMock(
        return_value=_FakeStreamManager(
            [_text_delta_event("par"), _text_delta_event("tial")],
            final,
            error_at=1,
            error=error,
        )
    )
    rec = _DeltaRecorder()

    with caplog.at_level(logging.ERROR, logger="mira.llm.anthropic_client"):
        with pytest.raises(anthropic.APIStatusError):
            await svc.complete(
                system="sys",
                messages=[{"role": "user", "content": "hello"}],
                on_delta=rec.on_delta,
            )

    assert rec.deltas == ["par"]
    assert any("Anthropic API request failed" in r.message for r in caplog.records)


async def test_complete_with_tools_hands_preamble_to_callback(client):
    """A tool iteration's preamble is forwarded then handed to on_preamble; only the
    final no-tool reply is returned (post-tool text in that iteration is suppressed)."""
    svc, mock_api = client
    tool_final = _make_tool_use_response("tu-1", "run_hidden_tests", {}, text="Let me check")
    tool_final.stop_reason = "tool_use"
    final = _make_mock_response("All done")
    final.stop_reason = "end_turn"
    mock_api.messages.stream = MagicMock(
        side_effect=[
            _FakeStreamManager(
                [
                    _text_delta_event("Let me check"),
                    _tool_use_start_event(),
                    _text_delta_event("internal-after-tool"),
                ],
                tool_final,
            ),
            _FakeStreamManager(
                [_text_delta_event("All"), _text_delta_event(" done")], final
            ),
        ]
    )
    rec = _DeltaRecorder()
    tool_executor = AsyncMock(return_value="tests passed")

    result = await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools=[{"name": "run_hidden_tests", "description": "runs", "input_schema": {}}],
        tool_executor=tool_executor,
        on_delta=rec.on_delta,
        on_preamble=rec.on_preamble,
    )

    assert result == "All done"
    # Preamble forwarded; text after the tool block never forwarded.
    assert rec.deltas == ["Let me check", "All", " done"]
    # The preamble is handed to on_preamble for the caller to persist.
    assert rec.preambles == ["Let me check"]
    tool_executor.assert_called_once()
    mock_api.messages.create.assert_not_called()


async def test_complete_with_tools_no_preamble_when_tool_iteration_has_no_text(client):
    svc, mock_api = client
    tool_final = _make_tool_use_response("tu-1", "run_hidden_tests", {})
    tool_final.stop_reason = "tool_use"
    final = _make_mock_response("Done")
    final.stop_reason = "end_turn"
    mock_api.messages.stream = MagicMock(
        side_effect=[
            _FakeStreamManager([_tool_use_start_event()], tool_final),
            _FakeStreamManager([_text_delta_event("Done")], final),
        ]
    )
    rec = _DeltaRecorder()

    result = await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools=[{"name": "run_hidden_tests", "description": "runs", "input_schema": {}}],
        tool_executor=AsyncMock(return_value="ok"),
        on_delta=rec.on_delta,
        on_preamble=rec.on_preamble,
    )

    assert result == "Done"
    assert rec.deltas == ["Done"]
    assert rec.preambles == []


async def test_complete_with_tools_streaming_raises_max_tokens_on_final(client):
    svc, mock_api = client
    final = _make_truncated_response("trunc")
    mock_api.messages.stream = MagicMock(
        return_value=_FakeStreamManager([_text_delta_event("trunc")], final)
    )
    rec = _DeltaRecorder()

    with pytest.raises(MaxTokensExceededError) as exc_info:
        await svc.complete_with_tools(
            system="sys",
            messages=[{"role": "user", "content": "go"}],
            tools=[],
            tool_executor=AsyncMock(return_value="unused"),
            on_delta=rec.on_delta,
        )

    assert exc_info.value.partial_text == "trunc"
    assert rec.deltas == ["trunc"]


async def test_complete_without_on_delta_does_not_stream(client):
    """The non-streaming path must keep using messages.create()."""
    svc, mock_api = client
    mock_api.messages.create.return_value = _make_mock_response("plain")
    mock_api.messages.stream = MagicMock()

    result = await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
    )

    assert result == "plain"
    mock_api.messages.stream.assert_not_called()


async def test_complete_omits_system_when_none(client):
    """system=None must be omitted entirely — the API rejects a null system."""
    svc, mock_api = client
    mock_api.messages.create.return_value = _make_mock_response('{"is_safe": true}')

    await svc.complete(
        system=None,
        messages=[{"role": "user", "content": "screen this"}],
    )

    call_kwargs = mock_api.messages.create.call_args.kwargs
    assert "system" not in call_kwargs


# ---------------------------------------------------------------------------
# Prompt-caching breakpoints (explicit, not top-level auto)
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


def test_messages_with_cache_anchors_on_second_to_last_message():
    msgs = [
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "<ctx>u2"},
    ]
    out = _messages_with_cache(msgs)
    # The volatile final turn is untouched...
    assert out[-1] == {"role": "user", "content": "<ctx>u2"}
    # ...and the breakpoint lands on the prior (stable) assistant turn.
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


async def test_complete_with_cache_sends_cached_system_not_top_level(client):
    svc, mock_api = client
    mock_api.messages.create.return_value = _make_mock_response("ok")

    await svc.complete(
        system="big static persona",
        messages=[
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": "a1"},
            {"role": "user", "content": "u2"},
        ],
        cache=True,
    )

    kwargs = mock_api.messages.create.call_args.kwargs
    # No top-level cache_control — caching is via explicit block breakpoints.
    assert "cache_control" not in kwargs
    assert kwargs["system"][-1]["cache_control"] == {"type": "ephemeral"}
    assert kwargs["messages"][-2]["content"][-1]["cache_control"] == {"type": "ephemeral"}


async def test_complete_with_tools_caches_static_system_each_iteration(client):
    svc, mock_api = client
    tool_response = _make_tool_use_response("tu-1", "do_thing", {})
    text_response = _make_mock_response("done")
    mock_api.messages.create.side_effect = [tool_response, text_response]

    await svc.complete_with_tools(
        system="big static persona",
        messages=[{"role": "user", "content": "go"}],
        tools=[{"name": "do_thing", "description": "x", "input_schema": {}}],
        tool_executor=AsyncMock(return_value="result"),
        cache=True,
    )

    for call in mock_api.messages.create.call_args_list:
        assert "cache_control" not in call.kwargs
        assert call.kwargs["system"][-1]["cache_control"] == {"type": "ephemeral"}


class _FakeToolBlock:
    type = "tool_use"

    def __init__(self, id_: str, name: str, input_: dict) -> None:
        self.id = id_
        self.name = name
        self.input = input_

    def model_dump(self, mode="python"):
        return {"type": "tool_use", "id": self.id, "name": self.name, "input": self.input}


async def test_complete_with_tools_invokes_on_tool_cycle(client):
    svc, mock_api = client
    tool_block = _FakeToolBlock("tu-9", "do_thing", {"x": 1})
    tool_response = MagicMock()
    tool_response.content = [tool_block]
    text_response = _make_mock_response("finished")
    mock_api.messages.create.side_effect = [tool_response, text_response]

    cycles: list[tuple] = []

    async def on_tool_cycle(tool_use, tool_results):
        cycles.append((tool_use, tool_results))

    await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools=[],
        tool_executor=AsyncMock(return_value="the result"),
        on_tool_cycle=on_tool_cycle,
    )

    assert len(cycles) == 1
    tool_use, tool_results = cycles[0]
    assert tool_use == [{"type": "tool_use", "id": "tu-9", "name": "do_thing", "input": {"x": 1}}]
    assert tool_results == [
        {"type": "tool_result", "tool_use_id": "tu-9", "content": "the result"}
    ]


async def test_complete_with_tools_invokes_on_tool_use_before_execution(client):
    """on_tool_use fires with each tool name, before that tool actually runs, so a
    'using <tool>' notice reaches the user during the wait for the result."""
    svc, mock_api = client
    tool_response = _make_tool_use_response(
        "tu-1", "get_objectives_overview", {"course_run_slug": "x"}
    )
    text_response = _make_mock_response("done")
    mock_api.messages.create.side_effect = [tool_response, text_response]

    events: list[str] = []

    async def on_tool_use(name: str) -> None:
        events.append(f"notice:{name}")

    async def tool_executor(name: str, tool_input: dict) -> str:
        events.append(f"exec:{name}")
        return "result"

    await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools=[],
        tool_executor=tool_executor,
        on_tool_use=on_tool_use,
    )

    assert events == [
        "notice:get_objectives_overview",
        "exec:get_objectives_overview",
    ]
