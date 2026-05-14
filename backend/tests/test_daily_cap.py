"""Tests for daily token spend cap (Layer C) and usage tracking."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mira.llm.anthropic_client import AnthropicClient, DailyCapExceededError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_mock_response(text: str, input_tokens: int = 100, output_tokens: int = 50) -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = text
    response = MagicMock()
    response.content = [block]
    response.usage = MagicMock()
    response.usage.input_tokens = input_tokens
    response.usage.output_tokens = output_tokens
    return response


class FakeUsageRepo:
    def __init__(self) -> None:
        # (user_id, date) -> (input, output, cache_read, cache_creation)
        self._data: dict[tuple[int, str], tuple[int, int, int, int]] = {}

    async def increment_usage(
        self,
        user_id: int,
        date: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cache_read_tokens: int = 0,
        cache_creation_tokens: int = 0,
        label: str = "",
    ) -> None:
        existing = self._data.get((user_id, date), (0, 0, 0, 0))
        self._data[(user_id, date)] = (
            existing[0] + input_tokens,
            existing[1] + output_tokens,
            existing[2] + cache_read_tokens,
            existing[3] + cache_creation_tokens,
        )

    async def get_usage(self, user_id: int, date: str) -> tuple[int, int]:
        row = self._data.get((user_id, date), (0, 0, 0, 0))
        return (row[0], row[1])

    async def get_effective_input_usage(
        self,
        user_id: int,
        date: str,
        *,
        cache_read_weight: float = 0.10,
        cache_creation_weight: float = 1.25,
    ) -> tuple[int, int]:
        inp, out, cr, cc = self._data.get((user_id, date), (0, 0, 0, 0))
        effective = inp + int(round(cr * cache_read_weight)) + int(round(cc * cache_creation_weight))
        return (effective, out)


class FakeConfigRepo:
    def __init__(self, values: dict[str, str]) -> None:
        self._values = values

    async def get(self, key: str) -> str | None:
        return self._values.get(key)


# ---------------------------------------------------------------------------
# Layer C: daily cap enforcement
# ---------------------------------------------------------------------------


@pytest.fixture
def client_with_repos():
    usage_repo = FakeUsageRepo()
    config_repo = FakeConfigRepo({
        "daily_input_token_cap": "500",
        "daily_output_token_cap": "200",
        "tool_use_loop_cap": "10",
    })
    with patch("mira.llm.anthropic_client.AsyncAnthropic") as MockAnthropic:
        mock_api = MockAnthropic.return_value
        mock_api.messages.create = AsyncMock()
        svc = AnthropicClient(
            api_key="test-key",
            model="claude-test",
            config_repo=config_repo,
            usage_repo=usage_repo,
        )
        yield svc, mock_api, usage_repo


async def test_daily_cap_blocks_after_limit(client_with_repos):
    """After seeding llm_usage at the cap, next LLM call raises DailyCapExceededError."""
    svc, mock_api, usage_repo = client_with_repos

    # Seed usage at exactly the input cap
    from datetime import datetime, timezone
    today = datetime.now(timezone.utc).date().isoformat()
    await usage_repo.increment_usage(user_id=1, date=today, model="test", input_tokens=500, output_tokens=0)

    with pytest.raises(DailyCapExceededError):
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            user_id=1,
        )

    mock_api.messages.create.assert_not_called()


async def test_daily_cap_blocks_on_output_cap(client_with_repos):
    """Output token cap also triggers DailyCapExceededError."""
    svc, mock_api, usage_repo = client_with_repos

    from datetime import datetime, timezone
    today = datetime.now(timezone.utc).date().isoformat()
    await usage_repo.increment_usage(user_id=2, date=today, model="test", input_tokens=0, output_tokens=200)

    with pytest.raises(DailyCapExceededError):
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            user_id=2,
        )

    mock_api.messages.create.assert_not_called()


async def test_usage_incremented_after_call(client_with_repos):
    """After a successful complete() call, llm_usage is updated with token counts."""
    svc, mock_api, usage_repo = client_with_repos
    mock_api.messages.create.return_value = _make_mock_response(
        "hi", input_tokens=42, output_tokens=17
    )

    await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
        user_id=3,
    )

    from datetime import datetime, timezone
    today = datetime.now(timezone.utc).date().isoformat()
    inp, out = await usage_repo.get_usage(user_id=3, date=today)
    assert inp == 42
    assert out == 17


async def test_usage_not_tracked_without_user_id(client_with_repos):
    """When user_id is None, no usage is recorded (background auto-title calls, etc.)."""
    svc, mock_api, usage_repo = client_with_repos
    mock_api.messages.create.return_value = _make_mock_response(
        "hi", input_tokens=100, output_tokens=50
    )

    await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
        user_id=None,
    )

    # Nothing stored for any user
    assert not usage_repo._data


async def test_daily_cap_trips_on_weighted_cache_read(client_with_repos):
    """Cache-read tokens count toward the cap at 0.10× by default; 5000 cache_read = 500 effective."""
    svc, mock_api, usage_repo = client_with_repos

    from datetime import datetime, timezone
    today = datetime.now(timezone.utc).date().isoformat()
    # 5000 cache_read tokens × 0.10 = 500 effective input, equal to the configured cap (500).
    await usage_repo.increment_usage(
        user_id=10, date=today, model="test",
        input_tokens=0, output_tokens=0,
        cache_read_tokens=5000, cache_creation_tokens=0,
    )

    with pytest.raises(DailyCapExceededError):
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            user_id=10,
        )

    mock_api.messages.create.assert_not_called()


async def test_daily_cap_trips_on_weighted_cache_creation(client_with_repos):
    """Cache-creation tokens count toward the cap at 1.25× by default; 400 cache_creation = 500 effective."""
    svc, mock_api, usage_repo = client_with_repos

    from datetime import datetime, timezone
    today = datetime.now(timezone.utc).date().isoformat()
    # 400 cache_creation tokens × 1.25 = 500 effective input, equal to the configured cap (500).
    await usage_repo.increment_usage(
        user_id=11, date=today, model="test",
        input_tokens=0, output_tokens=0,
        cache_read_tokens=0, cache_creation_tokens=400,
    )

    with pytest.raises(DailyCapExceededError):
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            user_id=11,
        )

    mock_api.messages.create.assert_not_called()


async def test_daily_cap_below_weighted_threshold_does_not_trip(client_with_repos):
    """Cache tokens whose weighted total stays below cap do not block calls."""
    svc, mock_api, usage_repo = client_with_repos
    mock_api.messages.create.return_value = _make_mock_response("ok", input_tokens=1, output_tokens=1)

    from datetime import datetime, timezone
    today = datetime.now(timezone.utc).date().isoformat()
    # 4990 cache_read × 0.10 = 499 effective input, just under the 500 cap.
    await usage_repo.increment_usage(
        user_id=12, date=today, model="test",
        input_tokens=0, output_tokens=0,
        cache_read_tokens=4990, cache_creation_tokens=0,
    )

    result = await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
        user_id=12,
    )
    assert result == "ok"


async def test_daily_cap_weights_overridable_via_config():
    """Config-provided weights override the 0.10 / 1.25 defaults."""
    usage_repo = FakeUsageRepo()
    config_repo = FakeConfigRepo({
        "daily_input_token_cap": "500",
        "daily_output_token_cap": "200",
        # Set cache weights to zero — even huge cache totals must not trip the cap.
        "cap_cache_read_weight": "0.0",
        "cap_cache_creation_weight": "0.0",
    })
    with patch("mira.llm.anthropic_client.AsyncAnthropic") as MockAnthropic:
        mock_api = MockAnthropic.return_value
        mock_api.messages.create = AsyncMock(
            return_value=_make_mock_response("ok", input_tokens=1, output_tokens=1)
        )
        svc = AnthropicClient(
            api_key="test-key",
            model="claude-test",
            config_repo=config_repo,
            usage_repo=usage_repo,
        )

        from datetime import datetime, timezone
        today = datetime.now(timezone.utc).date().isoformat()
        await usage_repo.increment_usage(
            user_id=13, date=today, model="test",
            input_tokens=0, output_tokens=0,
            cache_read_tokens=1_000_000, cache_creation_tokens=1_000_000,
        )

        # Should NOT raise; cache weights are zero so effective input stays at 0.
        result = await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            user_id=13,
        )
        assert result == "ok"


async def test_cap_not_enforced_without_user_id(client_with_repos):
    """When user_id is None, daily cap is skipped and the LLM is always called."""
    svc, mock_api, usage_repo = client_with_repos
    # Configure repos with a zero cap so any usage would trigger it
    config_repo = FakeConfigRepo({
        "daily_input_token_cap": "0",
        "daily_output_token_cap": "0",
    })
    svc._config_repo = config_repo
    mock_api.messages.create.return_value = _make_mock_response("hi")

    # Should NOT raise even though cap is 0
    result = await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
        user_id=None,
    )
    assert result == "hi"
    mock_api.messages.create.assert_called_once()


# ---------------------------------------------------------------------------
# Layer B: tool-use loop cap
# ---------------------------------------------------------------------------


def _make_tool_use_response() -> MagicMock:
    tool_block = MagicMock()
    tool_block.type = "tool_use"
    tool_block.id = "tu-1"
    tool_block.name = "do_thing"
    tool_block.input = {}
    response = MagicMock()
    response.content = [tool_block]
    response.usage = MagicMock()
    response.usage.input_tokens = 10
    response.usage.output_tokens = 5
    return response


async def test_tool_loop_cap_terminates():
    """complete_with_tools terminates after tool_use_loop_cap iterations."""
    usage_repo = FakeUsageRepo()
    config_repo = FakeConfigRepo({
        "tool_use_loop_cap": "3",
        "daily_input_token_cap": "999999",
        "daily_output_token_cap": "999999",
    })

    with patch("mira.llm.anthropic_client.AsyncAnthropic") as MockAnthropic:
        mock_api = MockAnthropic.return_value
        # Always return a tool-use response (infinite loop without cap)
        mock_api.messages.create = AsyncMock(return_value=_make_tool_use_response())

        svc = AnthropicClient(
            api_key="test-key",
            model="claude-test",
            config_repo=config_repo,
            usage_repo=usage_repo,
        )

        tool_executor = AsyncMock(return_value="tool result")
        result = await svc.complete_with_tools(
            system="sys",
            messages=[{"role": "user", "content": "go"}],
            tools=[{"name": "do_thing", "description": "does thing", "input_schema": {}}],
            tool_executor=tool_executor,
            user_id=None,
        )

        # Should have terminated after 3 iterations (cap=3, so iterations 1,2,3 pass, 4th would exceed)
        assert mock_api.messages.create.call_count == 3
        assert "[Response truncated" in result


async def test_tool_loop_cap_default_is_twenty():
    """Without config, tool-use loop cap defaults to 20."""
    with patch("mira.llm.anthropic_client.AsyncAnthropic") as MockAnthropic:
        mock_api = MockAnthropic.return_value
        mock_api.messages.create = AsyncMock(return_value=_make_tool_use_response())

        svc = AnthropicClient(api_key="test-key", model="claude-test")
        tool_executor = AsyncMock(return_value="result")

        await svc.complete_with_tools(
            system="sys",
            messages=[{"role": "user", "content": "go"}],
            tools=[],
            tool_executor=tool_executor,
            user_id=None,
        )

        assert mock_api.messages.create.call_count == 20
