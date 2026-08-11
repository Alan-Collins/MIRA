"""Tests for the student spend limit (Layer C) and usage tracking.

The limit is service-level policy — one dollar figure per day or week, priced
from the manager's rate card — so these tests drive ``LLMService`` with a
hand-written fake provider: the provider never runs when a call is blocked
pre-flight.
"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from mira.llm.base import LLMResponse, LLMUsage, SpendLimitExceededError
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
        # (user_id, date, batch) -> (input, output, cache_read, cache_creation)
        self._data: dict[tuple[int, str, bool], tuple[int, int, int, int]] = {}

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
        batch: bool = False,
    ) -> None:
        key = (user_id, date, batch)
        existing = self._data.get(key, (0, 0, 0, 0))
        self._data[key] = (
            existing[0] + input_tokens,
            existing[1] + output_tokens,
            existing[2] + cache_read_tokens,
            existing[3] + cache_creation_tokens,
        )

    async def get_usage(self, user_id: int, date: str) -> tuple[int, int]:
        totals = [v for (uid, d, _), v in self._data.items() if uid == user_id and d == date]
        return (sum(t[0] for t in totals), sum(t[1] for t in totals))

    async def totals_in_range(self, user_id: int, start_date: str, end_date: str):
        from mira.storage.usage_repository import UsageTotals

        summed: dict[bool, list[int]] = {}
        for (uid, date, batch), row in self._data.items():
            if uid != user_id or not (start_date <= date <= end_date):
                continue
            acc = summed.setdefault(batch, [0, 0, 0, 0])
            for i in range(4):
                acc[i] += row[i]
        return [
            UsageTotals(
                batch=batch,
                input_tokens=acc[0],
                output_tokens=acc[1],
                cache_read_tokens=acc[2],
                cache_creation_tokens=acc[3],
            )
            for batch, acc in sorted(summed.items())
        ]


class FakeConfigRepo:
    def __init__(self, values: dict[str, str]) -> None:
        self._values = values

    async def get(self, key: str) -> str | None:
        return self._values.get(key)


class FakeCourseRepo:
    def __init__(self, timezone_name: str) -> None:
        self._timezone = timezone_name

    async def list_runs(self):
        class Run:
            timezone = self._timezone
            published = True

        return [Run()]


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


# Sonnet-shaped rates: 1M input = $3, 1M output = $15.
_PRICES = {
    "llm_price_input": "3.00",
    "llm_price_output": "15.00",
    "llm_price_cache_write": "3.75",
    "llm_price_cache_read": "0.30",
    "llm_price_batch_input": "1.50",
    "llm_price_batch_output": "7.50",
    "llm_price_batch_cache_write": "1.875",
    "llm_price_batch_cache_read": "0.15",
}


# ---------------------------------------------------------------------------
# Layer C: spend limit enforcement
# ---------------------------------------------------------------------------


@pytest.fixture
def client_with_repos():
    usage_repo = FakeUsageRepo()
    config_repo = FakeConfigRepo({
        **_PRICES,
        # $3.00/day — exactly 1M input tokens' worth.
        "student_spend_limit_usd": "3.00",
        "tool_use_loop_cap": "10",
    })
    provider = FakeProvider(response=_response())
    svc = LLMService(
        provider=provider,
        config_repo=config_repo,
        usage_repo=usage_repo,
    )
    return svc, provider, usage_repo


async def test_spend_limit_blocks_once_reached(client_with_repos):
    svc, provider, usage_repo = client_with_repos

    await usage_repo.increment_usage(
        user_id=1, date=_today(), model="test", input_tokens=1_000_000, output_tokens=0,
    )

    with pytest.raises(SpendLimitExceededError):
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            user_id=1,
        )

    assert provider.calls == 0


async def test_output_heavy_usage_reaches_the_same_limit(client_with_repos):
    """The point of pricing the limit: output alone can exhaust it."""
    svc, provider, usage_repo = client_with_repos

    await usage_repo.increment_usage(
        user_id=2, date=_today(), model="test", input_tokens=0, output_tokens=200_000,
    )

    with pytest.raises(SpendLimitExceededError):
        await svc.complete(
            system="sys",
            messages=[{"role": "user", "content": "hello"}],
            user_id=2,
        )

    assert provider.calls == 0


async def test_spend_below_the_limit_does_not_block(client_with_repos):
    svc, provider, usage_repo = client_with_repos
    provider._response = _response("ok", input_tokens=1, output_tokens=1)

    await usage_repo.increment_usage(
        user_id=3, date=_today(), model="test", input_tokens=900_000, output_tokens=0,
    )

    assert await svc.complete(
        system="sys", messages=[{"role": "user", "content": "hello"}], user_id=3,
    ) == "ok"


async def test_cache_tokens_count_at_their_own_rates(client_with_repos):
    """4M cache reads at $0.30/M is $1.20 — under a $3 limit even though the
    raw token count dwarfs it."""
    svc, provider, usage_repo = client_with_repos
    provider._response = _response("ok", input_tokens=1, output_tokens=1)

    await usage_repo.increment_usage(
        user_id=4, date=_today(), model="test", input_tokens=0, output_tokens=0,
        cache_read_tokens=4_000_000,
    )
    assert await svc.complete(
        system="sys", messages=[{"role": "user", "content": "hi"}], user_id=4,
    ) == "ok"

    # Another 6M cache reads ($1.80 more) crosses $3.00.
    await usage_repo.increment_usage(
        user_id=4, date=_today(), model="test", input_tokens=0, output_tokens=0,
        cache_read_tokens=6_000_000,
    )
    with pytest.raises(SpendLimitExceededError):
        await svc.complete(
            system="sys", messages=[{"role": "user", "content": "hi"}], user_id=4,
        )


async def test_batch_usage_is_priced_at_batch_rates(client_with_repos):
    """1M batched input is $1.50, not $3.00 — half the limit, so it passes."""
    svc, provider, usage_repo = client_with_repos
    provider._response = _response("ok", input_tokens=1, output_tokens=1)

    await usage_repo.increment_usage(
        user_id=5, date=_today(), model="test", input_tokens=1_000_000, output_tokens=0,
        batch=True,
    )
    assert await svc.complete(
        system="sys", messages=[{"role": "user", "content": "hi"}], user_id=5,
    ) == "ok"


async def test_zero_limit_means_unlimited():
    usage_repo = FakeUsageRepo()
    config_repo = FakeConfigRepo({**_PRICES, "student_spend_limit_usd": "0"})
    provider = FakeProvider(response=_response("hi", input_tokens=1, output_tokens=1))
    svc = LLMService(provider=provider, config_repo=config_repo, usage_repo=usage_repo)

    await usage_repo.increment_usage(
        user_id=6, date=_today(), model="test", input_tokens=50_000_000, output_tokens=0,
    )
    assert await svc.complete(
        system="sys", messages=[{"role": "user", "content": "hi"}], user_id=6,
    ) == "hi"


async def test_weekly_limit_counts_earlier_days_of_the_week():
    usage_repo = FakeUsageRepo()
    config_repo = FakeConfigRepo({
        **_PRICES,
        "student_spend_limit_usd": "3.00",
        "student_spend_limit_period": "week",
        "usage_timezone": "UTC",
    })
    provider = FakeProvider(response=_response())
    svc = LLMService(provider=provider, config_repo=config_repo, usage_repo=usage_repo)

    now = datetime.now(timezone.utc)
    monday = (now.date().toordinal() - now.weekday())
    monday_iso = datetime.fromordinal(monday).date().isoformat()
    await usage_repo.increment_usage(
        user_id=7, date=monday_iso, model="test", input_tokens=1_000_000, output_tokens=0,
    )

    with pytest.raises(SpendLimitExceededError):
        await svc.complete(
            system="sys", messages=[{"role": "user", "content": "hi"}], user_id=7,
        )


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


async def test_usage_is_recorded_under_the_local_usage_date():
    """The row's date is the student's local date, which is what the day and
    week boundaries are measured in."""
    usage_repo = FakeUsageRepo()
    config_repo = FakeConfigRepo({**_PRICES, "usage_timezone": "Pacific/Kiritimati"})
    provider = FakeProvider(response=_response("hi", input_tokens=5, output_tokens=5))
    svc = LLMService(provider=provider, config_repo=config_repo, usage_repo=usage_repo)

    await svc.complete(
        system="sys", messages=[{"role": "user", "content": "hello"}], user_id=8,
    )

    expected = (
        datetime.now(timezone.utc).astimezone(ZoneInfo("Pacific/Kiritimati")).date().isoformat()
    )
    assert [key[1] for key in usage_repo._data] == [expected]


async def test_usage_date_falls_back_to_the_course_run_timezone():
    usage_repo = FakeUsageRepo()
    config_repo = FakeConfigRepo(dict(_PRICES))
    provider = FakeProvider(response=_response("hi", input_tokens=5, output_tokens=5))
    svc = LLMService(
        provider=provider,
        config_repo=config_repo,
        usage_repo=usage_repo,
        course_repo=FakeCourseRepo("Pacific/Kiritimati"),
    )

    await svc.complete(
        system="sys", messages=[{"role": "user", "content": "hello"}], user_id=9,
    )

    expected = (
        datetime.now(timezone.utc).astimezone(ZoneInfo("Pacific/Kiritimati")).date().isoformat()
    )
    assert [key[1] for key in usage_repo._data] == [expected]


async def test_usage_not_tracked_without_user_id(client_with_repos):
    """When user_id is None, no usage is recorded (background auto-title calls, etc.)."""
    svc, provider, usage_repo = client_with_repos

    await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
        user_id=None,
    )

    assert not usage_repo._data


async def test_limit_not_enforced_without_user_id(client_with_repos):
    """An unattributed call has no student to bill, so nothing to enforce against."""
    svc, provider, usage_repo = client_with_repos
    svc._config_repo = FakeConfigRepo({**_PRICES, "student_spend_limit_usd": "0.000001"})
    provider._response = _response("hi")

    result = await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hello"}],
        user_id=None,
    )
    assert result == "hi"
    assert provider.calls == 1


async def test_tool_loop_rechecks_the_limit_between_iterations():
    """A long tool loop can cross the limit mid-turn; the next iteration stops."""
    usage_repo = FakeUsageRepo()
    config_repo = FakeConfigRepo({
        **_PRICES, "student_spend_limit_usd": "3.00", "tool_use_loop_cap": "10",
    })
    provider = FakeProvider(response=_tool_response())
    svc = LLMService(provider=provider, config_repo=config_repo, usage_repo=usage_repo)

    async def tool_executor(name, tool_input):
        # Blow the budget while the loop is running.
        await usage_repo.increment_usage(
            user_id=20, date=_today(), model="test",
            input_tokens=1_000_000, output_tokens=0,
        )
        return "tool result"

    with pytest.raises(SpendLimitExceededError):
        await svc.complete_with_tools(
            system="sys",
            messages=[{"role": "user", "content": "go"}],
            tools=[{"name": "do_thing", "description": "does thing", "input_schema": {}}],
            tool_executor=tool_executor,
            user_id=20,
        )
    assert provider.calls == 1


# ---------------------------------------------------------------------------
# Layer B: tool-use loop cap
# ---------------------------------------------------------------------------


async def test_tool_loop_cap_terminates():
    """complete_with_tools terminates after tool_use_loop_cap iterations."""
    usage_repo = FakeUsageRepo()
    config_repo = FakeConfigRepo({
        "tool_use_loop_cap": "3",
        "student_spend_limit_usd": "0",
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
