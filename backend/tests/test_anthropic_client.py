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
