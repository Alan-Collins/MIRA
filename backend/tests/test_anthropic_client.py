"""Tests for AnthropicClient — output_config pass-through, no prefill."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import anthropic
import httpx
import pytest

from mira.llm.anthropic_client import AnthropicClient, MaxTokensExceededError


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


def _make_tool_use_response(tool_use_id: str, tool_name: str, tool_input: dict) -> MagicMock:
    tool_block = MagicMock()
    tool_block.type = "tool_use"
    tool_block.id = tool_use_id
    tool_block.name = tool_name
    tool_block.input = tool_input
    response = MagicMock()
    response.content = [tool_block]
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
