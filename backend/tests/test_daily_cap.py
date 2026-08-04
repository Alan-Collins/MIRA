"""Tests for daily token spend cap (Layer C) and usage tracking.

The cap math (config-driven weights, effective-input weighting) is service-level
policy, so these tests drive ``LLMService`` with a hand-written fake provider —
the provider never runs when a call is capped pre-flight.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from mira.llm.base import DailyCapExceededError, LLMResponse, LLMUsage
from mira.llm.service import LLMService


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _response(
    text: str = "ok",
    *,
    input_tokens: int = 100,
    output_tokens: int = 50,
    stop_reason: str = "end_turn",
    model: str = "claude-test",
) -> LLMResponse:
    return LLMResponse(
        content=[{"type": "text", "text": text}],
        stop_reason=stop_reason,
        usage=LLMUsage(input_tokens=input_tokens, output_tokens=output_tokens),
        model=model,
    )


def _tool_response(model: str = "claude-test") -> LLMResponse:
    return LLMResponse(
        content=[{"type": "tool_use", "id": "tu-1", "name": "do_thing", "input": {}}],
        stop_reason="tool_use",
        usage=LLMUsage(input_tokens=10, output_tokens=5),
        model=model,
    )


class FakeProvider:
    """Returns a fixed response (or a queue of responses); records call count."""

    name = "fake"
    display_name = "Fake"
    default_model = "claude-test"

    def model_for_tier(self, tier: str) -> str:
        return self.default_model

    def __init__(self, *, response: LLMResponse | None = None, responses=None) -> None:
        self._response = response
        self._responses = list(responses) if responses is not None else None
        self.calls = 0

    async def generate(self, request, *, on_delta=None) -> LLMResponse:
        self.calls += 1
        if self._responses is not None:
            return self._responses.pop(0)
        assert self._response is not None
        return self._response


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


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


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
    provider = FakeProvider(response=_response())
    svc = LLMService(
        provider=provider,
        config_repo=config_repo,
        usage_repo=usage_repo,
    )
    return svc, provider, usage_repo


async def test_daily_cap_blocks_after_limit(client_with_repos):
    """After seeding llm_usage at the cap, next LLM call raises DailyCapExceededError."""
    svc, provider, usage_repo = client_with_repos

    await usage_repo.increment_usage(user_id=1, date=_today(), model="test", input_tokens=500, output_tokens=0)

    with pytest.raises(DailyCapExceededError):
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            user_id=1,
        )

    assert provider.calls == 0


async def test_daily_cap_blocks_on_output_cap(client_with_repos):
    """Output token cap also triggers DailyCapExceededError."""
    svc, provider, usage_repo = client_with_repos

    await usage_repo.increment_usage(user_id=2, date=_today(), model="test", input_tokens=0, output_tokens=200)

    with pytest.raises(DailyCapExceededError):
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            user_id=2,
        )

    assert provider.calls == 0


async def test_usage_incremented_after_call(client_with_repos):
    """After a successful complete() call, llm_usage is updated with token counts."""
    svc, provider, usage_repo = client_with_repos
    provider._response = _response("hi", input_tokens=42, output_tokens=17)

    await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
        user_id=3,
    )

    inp, out = await usage_repo.get_usage(user_id=3, date=_today())
    assert inp == 42
    assert out == 17


async def test_usage_not_tracked_without_user_id(client_with_repos):
    """When user_id is None, no usage is recorded (background auto-title calls, etc.)."""
    svc, provider, usage_repo = client_with_repos

    await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
        user_id=None,
    )

    assert not usage_repo._data


async def test_daily_cap_trips_on_weighted_cache_read(client_with_repos):
    """Cache-read tokens count toward the cap at 0.10× by default; 5000 cache_read = 500 effective."""
    svc, provider, usage_repo = client_with_repos

    # 5000 cache_read tokens × 0.10 = 500 effective input, equal to the configured cap (500).
    await usage_repo.increment_usage(
        user_id=10, date=_today(), model="test",
        input_tokens=0, output_tokens=0,
        cache_read_tokens=5000, cache_creation_tokens=0,
    )

    with pytest.raises(DailyCapExceededError):
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            user_id=10,
        )

    assert provider.calls == 0


async def test_daily_cap_trips_on_weighted_cache_creation(client_with_repos):
    """Cache-creation tokens count toward the cap at 1.25× by default; 400 cache_creation = 500 effective."""
    svc, provider, usage_repo = client_with_repos

    # 400 cache_creation tokens × 1.25 = 500 effective input, equal to the configured cap (500).
    await usage_repo.increment_usage(
        user_id=11, date=_today(), model="test",
        input_tokens=0, output_tokens=0,
        cache_read_tokens=0, cache_creation_tokens=400,
    )

    with pytest.raises(DailyCapExceededError):
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            user_id=11,
        )

    assert provider.calls == 0


async def test_daily_cap_below_weighted_threshold_does_not_trip(client_with_repos):
    """Cache tokens whose weighted total stays below cap do not block calls."""
    svc, provider, usage_repo = client_with_repos
    provider._response = _response("ok", input_tokens=1, output_tokens=1)

    # 4990 cache_read × 0.10 = 499 effective input, just under the 500 cap.
    await usage_repo.increment_usage(
        user_id=12, date=_today(), model="test",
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
    provider = FakeProvider(response=_response("ok", input_tokens=1, output_tokens=1))
    svc = LLMService(
        provider=provider,
        config_repo=config_repo,
        usage_repo=usage_repo,
    )

    await usage_repo.increment_usage(
        user_id=13, date=_today(), model="test",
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
    svc, provider, usage_repo = client_with_repos
    # Configure repos with a zero cap so any usage would trigger it
    svc._config_repo = FakeConfigRepo({
        "daily_input_token_cap": "0",
        "daily_output_token_cap": "0",
    })
    provider._response = _response("hi")

    # Should NOT raise even though cap is 0
    result = await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
        user_id=None,
    )
    assert result == "hi"
    assert provider.calls == 1


# ---------------------------------------------------------------------------
# Layer B: tool-use loop cap
# ---------------------------------------------------------------------------


async def test_tool_loop_cap_terminates():
    """complete_with_tools terminates after tool_use_loop_cap iterations."""
    usage_repo = FakeUsageRepo()
    config_repo = FakeConfigRepo({
        "tool_use_loop_cap": "3",
        "daily_input_token_cap": "999999",
        "daily_output_token_cap": "999999",
    })
    provider = FakeProvider(response=_tool_response())
    svc = LLMService(
        provider=provider,
        config_repo=config_repo,
        usage_repo=usage_repo,
    )

    async def tool_executor(name, tool_input):
        return "tool result"

    result = await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools=[{"name": "do_thing", "description": "does thing", "input_schema": {}}],
        tool_executor=tool_executor,
        user_id=None,
    )

    # Should have terminated after 3 iterations (cap=3, so iterations 1,2,3 pass, 4th would exceed)
    assert provider.calls == 3
    assert "[Response truncated" in result


async def test_tool_loop_cap_default_is_twenty():
    """Without config, tool-use loop cap defaults to 20."""
    provider = FakeProvider(response=_tool_response())
    svc = LLMService(provider=provider)

    async def tool_executor(name, tool_input):
        return "result"

    await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools=[],
        tool_executor=tool_executor,
        user_id=None,
    )

    assert provider.calls == 20
