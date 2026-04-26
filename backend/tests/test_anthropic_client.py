"""Tests for AnthropicClient — output_config pass-through, no prefill."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from aibil.llm.anthropic_client import AnthropicClient


def _make_mock_response(text: str) -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = text
    response = MagicMock()
    response.content = [block]
    return response


@pytest.fixture
def client():
    with patch("aibil.llm.anthropic_client.AsyncAnthropic") as MockAnthropic:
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
