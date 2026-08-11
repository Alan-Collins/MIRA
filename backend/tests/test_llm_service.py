"""Service-level behavior of ``LLMService`` with a hand-written fake provider.

Covers everything the service owns independent of any vendor: the tool-use loop
(multi-iteration, loop cap, per-iteration cap re-check), the callback contract
(on_preamble / on_tool_cycle / on_tool_use ordering and shapes), the max-tokens
truncation signal, usage recording, model/max_tokens override resolution, and
provider-error logging.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import pytest

from mira.llm import base as llm_base
from mira.llm.base import (
    BatchNotSupportedError,
    BatchResult,
    SpendLimitExceededError,
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    LLMUsage,
    MaxTokensExceededError,
)
from mira.llm.registry import ProviderRegistry
from mira.llm.service import LLMService


# ---------------------------------------------------------------------------
# Response builders + fakes
# ---------------------------------------------------------------------------


def _text_response(
    text: str,
    *,
    stop_reason: str = "end_turn",
    model: str = "claude-test",
    input_tokens: int = 10,
    output_tokens: int = 5,
    cache_read: int = 0,
    cache_create: int = 0,
) -> LLMResponse:
    return LLMResponse(
        content=[{"type": "text", "text": text}] if text else [],
        stop_reason=stop_reason,
        usage=LLMUsage(input_tokens, output_tokens, cache_read, cache_create),
        model=model,
    )


def _tool_use_response(
    tool_id: str,
    name: str,
    tool_input: dict,
    *,
    text: str = "",
    stop_reason: str = "tool_use",
    model: str = "claude-test",
    input_tokens: int = 10,
    output_tokens: int = 5,
) -> LLMResponse:
    content: list[dict] = []
    if text:
        content.append({"type": "text", "text": text})
    content.append({"type": "tool_use", "id": tool_id, "name": name, "input": tool_input})
    return LLMResponse(
        content=content,
        stop_reason=stop_reason,
        usage=LLMUsage(input_tokens, output_tokens),
        model=model,
    )


class FakeProvider:
    """Serves a queue of canned responses, recording each request it receives.

    ``deltas_for`` maps a call index → list of text deltas to emit through
    ``on_delta`` before returning that call's response, so streaming pass-through
    can be exercised without a real stream.
    """

    name = "fake"
    display_name = "Fake"
    SUPPORTS_BATCH = False
    default_model = "fake-balanced"

    def model_for_tier(self, tier: str) -> str:
        return {"fast": "fake-fast", "best": "fake-best"}.get(tier, self.default_model)

    def __init__(self, responses) -> None:
        self._responses = list(responses)
        self.requests: list[LLMRequest] = []
        self.deltas_for: dict[int, list[str]] = {}

    async def generate(self, request, *, on_delta=None) -> LLMResponse:
        idx = len(self.requests)
        self.requests.append(request)
        if on_delta is not None:
            for delta in self.deltas_for.get(idx, []):
                await on_delta(delta)
        if not self._responses:
            raise AssertionError("FakeProvider ran out of canned responses")
        return self._responses.pop(0)


class RaisingProvider:
    name = "fake"
    display_name = "Fake"
    default_model = "fake-balanced"

    def model_for_tier(self, tier: str) -> str:
        return self.default_model

    def __init__(self, error: LLMProviderError) -> None:
        self._error = error
        self.calls = 0

    async def generate(self, request, *, on_delta=None) -> LLMResponse:
        self.calls += 1
        raise self._error


class FakeConfigRepo:
    def __init__(self, values: dict[str, str]) -> None:
        self._values = values

    async def get(self, key: str) -> str | None:
        return self._values.get(key)


class RecordingUsageRepo:
    def __init__(self) -> None:
        self.increments: list[tuple] = []
        self._data: dict[tuple[int, str, bool], tuple[int, int, int, int]] = {}

    async def increment_usage(
        self, user_id, date, model, input_tokens, output_tokens,
        cache_read_tokens=0, cache_creation_tokens=0, label="", batch=False,
    ) -> None:
        self.increments.append(
            (user_id, model, input_tokens, output_tokens, cache_read_tokens,
             cache_creation_tokens, label, batch)
        )
        key = (user_id, date, batch)
        existing = self._data.get(key, (0, 0, 0, 0))
        self._data[key] = (
            existing[0] + input_tokens,
            existing[1] + output_tokens,
            existing[2] + cache_read_tokens,
            existing[3] + cache_creation_tokens,
        )

    async def totals_in_range(self, user_id, start_date, end_date):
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
                batch=batch, input_tokens=acc[0], output_tokens=acc[1],
                cache_read_tokens=acc[2], cache_creation_tokens=acc[3],
            )
            for batch, acc in sorted(summed.items())
        ]


def _service(responses, *, max_tokens=8096, config=None, usage_repo=None, provider_cls=None):
    provider = (provider_cls or FakeProvider)(responses)
    svc = LLMService(
        provider=provider,
        max_tokens=max_tokens,
        config_repo=FakeConfigRepo(config) if config is not None else None,
        usage_repo=usage_repo,
    )
    return svc, provider


class _Recorder:
    def __init__(self) -> None:
        self.deltas: list[str] = []
        self.preambles: list[str] = []
        self.events: list[str] = []
        self.cycles: list[tuple] = []

    async def on_delta(self, text: str) -> None:
        self.deltas.append(text)

    async def on_preamble(self, text: str) -> None:
        self.preambles.append(text)
        self.events.append(f"preamble:{text}")

    async def on_tool_use(self, name: str) -> None:
        self.events.append(f"notice:{name}")

    async def on_tool_cycle(self, tool_use, tool_results) -> None:
        self.cycles.append((tool_use, tool_results))
        self.events.append("cycle")


# ---------------------------------------------------------------------------
# complete()
# ---------------------------------------------------------------------------


async def test_complete_returns_joined_text():
    svc, provider = _service([_text_response("hello there")])
    result = await svc.complete(system="sys", messages=[{"role": "user", "content": "hi"}])
    assert result == "hello there"


async def test_complete_builds_request_from_args():
    svc, provider = _service([_text_response("ok")])
    output_config = {"format": {"type": "json_schema"}}
    await svc.complete(
        system="sys",
        messages=[{"role": "user", "content": "hi"}],
        output_config=output_config,
        cache=True,
    )
    req = provider.requests[0]
    assert req.system == "sys"
    assert req.messages == [{"role": "user", "content": "hi"}]
    assert req.output_config == output_config
    assert req.cache is True
    assert req.tools is None


async def test_complete_resolves_default_model_and_max_tokens():
    """With no per-call model, the active provider maps the tier (default balanced)."""
    svc, provider = _service([_text_response("ok")], max_tokens=4096)
    await svc.complete(system="sys", messages=[])
    assert provider.requests[0].model == "fake-balanced"
    assert provider.requests[0].max_tokens == 4096


async def test_complete_applies_model_and_max_tokens_override():
    svc, provider = _service([_text_response("ok")], max_tokens=4096)
    await svc.complete(
        system="sys", messages=[], model="claude-override", max_tokens=123
    )
    assert provider.requests[0].model == "claude-override"
    assert provider.requests[0].max_tokens == 123


async def test_complete_raises_max_tokens_when_truncated():
    svc, provider = _service([_text_response("cut of", stop_reason="max_tokens")])
    with pytest.raises(MaxTokensExceededError) as exc_info:
        await svc.complete(system="sys", messages=[])
    assert exc_info.value.partial_text == "cut of"


async def test_complete_does_not_raise_on_end_turn():
    svc, provider = _service([_text_response("full", stop_reason="end_turn")])
    assert await svc.complete(system="sys", messages=[]) == "full"


async def test_complete_forwards_deltas_to_provider():
    svc, provider = _service([_text_response("Hello there", stop_reason="end_turn")])
    provider.deltas_for[0] = ["Hello", " there"]
    rec = _Recorder()
    result = await svc.complete(system="sys", messages=[], on_delta=rec.on_delta)
    assert rec.deltas == ["Hello", " there"]
    assert result == "Hello there"


async def test_complete_records_usage():
    usage_repo = RecordingUsageRepo()
    svc, provider = _service(
        [_text_response("hi", input_tokens=42, output_tokens=17, cache_read=3, cache_create=2, model="claude-x")],
        usage_repo=usage_repo,
    )
    await svc.complete(system="sys", messages=[], user_id=7, label="student")
    assert usage_repo.increments == [(7, "claude-x", 42, 17, 3, 2, "student", False)]


async def test_complete_logs_provider_error_and_reraises(caplog):
    error = LLMProviderError(
        "Internal server error", status_code=500, error_type="api_error", request_id="req_test_123"
    )
    svc = LLMService(provider=RaisingProvider(error))
    with caplog.at_level(logging.ERROR, logger="mira.llm.service"):
        with pytest.raises(LLMProviderError):
            await svc.complete(
                system="sys", messages=[{"role": "user", "content": "hello"}],
                cache=True, label="student",
            )
    message = next(r.message for r in caplog.records if "LLM API request failed" in r.message)
    assert "status=500" in message
    assert "request_id=req_test_123" in message
    assert "error_type=api_error" in message
    assert "error_message=Internal server error" in message
    assert "label=student" in message
    assert "cache=True" in message
    assert "messages=1" in message


# ---------------------------------------------------------------------------
# complete_with_tools()
# ---------------------------------------------------------------------------


async def test_complete_with_tools_returns_text_when_no_tool_called():
    svc, provider = _service([_text_response("Here is my answer.")])
    result = await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "help"}],
        tools=[{"name": "do_thing", "description": "x", "input_schema": {}}],
        tool_executor=_never_executor,
    )
    assert result == "Here is my answer."
    assert len(provider.requests) == 1


async def _never_executor(name, tool_input):
    raise AssertionError("tool_executor should not run")


async def test_complete_with_tools_loops_until_text_response():
    svc, provider = _service([
        _tool_use_response("tu-1", "create_exercise", {"kind": "x", "title": "T"}),
        _text_response("Exercise created!"),
    ])
    calls: list[tuple] = []

    async def executor(name, tool_input):
        calls.append((name, tool_input))
        return "Exercise created with ID 42."

    result = await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "make one"}],
        tools=[{"name": "create_exercise", "description": "x", "input_schema": {}}],
        tool_executor=executor,
    )
    assert result == "Exercise created!"
    assert len(provider.requests) == 2
    assert calls == [("create_exercise", {"kind": "x", "title": "T"})]


async def test_complete_with_tools_passes_tool_result_back():
    svc, provider = _service([
        _tool_use_response("tu-1", "create_exercise", {"title": "Recursion"}),
        _text_response("Done!"),
    ])

    async def executor(name, tool_input):
        return "Exercise created with ID 7."

    await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools=[],
        tool_executor=executor,
    )
    second_call_msgs = provider.requests[1].messages
    user_turn = second_call_msgs[-1]
    assert user_turn["role"] == "user"
    assert any(
        item.get("type") == "tool_result" and item.get("tool_use_id") == "tu-1"
        for item in user_turn["content"]
    )
    # The assistant turn appended between calls is plain dicts (already model_dumped).
    assistant_turn = second_call_msgs[-2]
    assert assistant_turn["role"] == "assistant"
    assert assistant_turn["content"] == [
        {"type": "tool_use", "id": "tu-1", "name": "create_exercise", "input": {"title": "Recursion"}}
    ]


async def test_complete_with_tools_on_tool_cycle_has_exact_persisted_shape():
    """Footgun 1: the serialized tool_use/tool_result dicts handlers persist must
    carry exactly the expected keys so replayed content_json stays byte-identical."""
    svc, provider = _service([
        _tool_use_response("tu-9", "do_thing", {"x": 1}),
        _text_response("finished"),
    ])
    rec = _Recorder()

    async def executor(name, tool_input):
        return "the result"

    await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools=[],
        tool_executor=executor,
        on_tool_cycle=rec.on_tool_cycle,
    )
    assert len(rec.cycles) == 1
    tool_use, tool_results = rec.cycles[0]
    assert tool_use == [{"type": "tool_use", "id": "tu-9", "name": "do_thing", "input": {"x": 1}}]
    assert set(tool_use[0]) == {"type", "id", "name", "input"}
    assert tool_results == [{"type": "tool_result", "tool_use_id": "tu-9", "content": "the result"}]
    assert set(tool_results[0]) == {"type", "tool_use_id", "content"}


async def test_complete_with_tools_callback_ordering():
    """Preamble is handed over, then a notice per tool before it runs, then the
    cycle callback fires once the results are in."""
    svc, provider = _service([
        _tool_use_response("tu-1", "run_tests", {}, text="Let me check"),
        _text_response("All done"),
    ])
    rec = _Recorder()

    async def executor(name, tool_input):
        rec.events.append(f"exec:{name}")
        return "tests passed"

    result = await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools=[{"name": "run_tests", "description": "x", "input_schema": {}}],
        tool_executor=executor,
        on_preamble=rec.on_preamble,
        on_tool_use=rec.on_tool_use,
        on_tool_cycle=rec.on_tool_cycle,
    )
    assert result == "All done"
    assert rec.events == ["preamble:Let me check", "notice:run_tests", "exec:run_tests", "cycle"]
    assert rec.preambles == ["Let me check"]


async def test_complete_with_tools_no_preamble_when_tool_iteration_has_no_text():
    svc, provider = _service([
        _tool_use_response("tu-1", "run_tests", {}),
        _text_response("Done"),
    ])
    rec = _Recorder()

    async def executor(name, tool_input):
        return "ok"

    await svc.complete_with_tools(
        system="sys",
        messages=[{"role": "user", "content": "go"}],
        tools=[],
        tool_executor=executor,
        on_preamble=rec.on_preamble,
    )
    assert rec.preambles == []


async def test_complete_with_tools_raises_max_tokens_on_final():
    svc, provider = _service([_text_response("trunc", stop_reason="max_tokens")])
    with pytest.raises(MaxTokensExceededError) as exc_info:
        await svc.complete_with_tools(
            system="sys",
            messages=[{"role": "user", "content": "go"}],
            tools=[],
            tool_executor=_never_executor,
        )
    assert exc_info.value.partial_text == "trunc"


async def test_complete_with_tools_rechecks_cap_each_iteration():
    """The spend limit is re-checked at the top of every loop iteration, so usage
    recorded during the loop can abort the next iteration."""
    usage_repo = RecordingUsageRepo()
    svc, provider = _service(
        [
            _tool_use_response("tu-1", "do_thing", {}, input_tokens=100, output_tokens=0),
            _text_response("should not be reached"),
        ],
        config={
            # 100 input tokens at $3/MTok is $0.0003 — exactly the limit.
            "llm_price_input": "3.00",
            "student_spend_limit_usd": "0.0003",
            "tool_use_loop_cap": "20",
        },
        usage_repo=usage_repo,
    )

    async def executor(name, tool_input):
        return "result"

    with pytest.raises(SpendLimitExceededError):
        await svc.complete_with_tools(
            system="sys",
            messages=[{"role": "user", "content": "go"}],
            tools=[{"name": "do_thing", "description": "x", "input_schema": {}}],
            tool_executor=executor,
            user_id=99,
        )
    # First iteration ran (recorded 100 input tokens); second iteration's cap
    # check tripped before any further provider call.
    assert len(provider.requests) == 1


async def test_complete_with_tools_logs_provider_error_with_iteration(caplog):
    error = LLMProviderError("Overloaded", status_code=529, error_type="overloaded_error")
    svc = LLMService(provider=RaisingProvider(error))
    with caplog.at_level(logging.ERROR, logger="mira.llm.service"):
        with pytest.raises(LLMProviderError):
            await svc.complete_with_tools(
                system="sys",
                messages=[{"role": "user", "content": "go"}],
                tools=[{"name": "t", "description": "x", "input_schema": {}}],
                tool_executor=_never_executor,
                label="mentor",
            )
    message = next(r.message for r in caplog.records if "LLM API request failed" in r.message)
    assert "operation=complete_with_tools" in message
    assert "status=529" in message
    assert "iteration=1" in message
    assert "tools=1" in message


# ---------------------------------------------------------------------------
# Provider resolution (registry-backed)
# ---------------------------------------------------------------------------


def _provider_class(pname, instance, *, configured=True, default_model="m-default"):
    """A registrable provider class whose ``create()`` yields a given fake."""

    class _P(LLMProvider):
        name = pname
        display_name = pname.title()

        @classmethod
        def is_configured(cls) -> bool:
            return configured

        @classmethod
        def create(cls) -> "LLMProvider":
            return instance

        async def generate(self, request, *, on_delta=None):  # pragma: no cover
            raise NotImplementedError("registry hands out the fake instance")

    _P.default_model = default_model
    return _P


class MutatingConfigRepo:
    """Serves a queue of values for ``llm_provider`` (one per read), fixed rest."""

    def __init__(self, provider_values, other=None) -> None:
        self._provider_values = list(provider_values)
        self._other = other or {}

    async def get(self, key: str) -> str | None:
        if key == "llm_provider":
            if self._provider_values:
                return self._provider_values.pop(0)
            return None
        return self._other.get(key)


async def test_resolution_config_beats_env_and_default():
    p_config = FakeProvider([_text_response("from-config")])
    p_env = FakeProvider([_text_response("from-env")])
    reg = ProviderRegistry()
    reg.register(_provider_class("cfg_provider", p_config))
    reg.register(_provider_class("env_provider", p_env))
    svc = LLMService(
        registry=reg,
        env_provider="env_provider",
        config_repo=FakeConfigRepo({"llm_provider": "cfg_provider"}),
    )
    result = await svc.complete(system="s", messages=[])
    assert result == "from-config"
    assert len(p_config.requests) == 1
    assert len(p_env.requests) == 0


async def test_resolution_env_beats_default_when_no_config():
    p_env = FakeProvider([_text_response("from-env")])
    p_anthropic = FakeProvider([_text_response("from-anthropic")])
    reg = ProviderRegistry()
    reg.register(_provider_class("anthropic", p_anthropic))
    reg.register(_provider_class("env_provider", p_env))
    svc = LLMService(
        registry=reg,
        env_provider="env_provider",
        config_repo=FakeConfigRepo({}),
    )
    assert await svc.complete(system="s", messages=[]) == "from-env"


async def test_resolution_falls_back_to_anthropic_default():
    p_anthropic = FakeProvider([_text_response("default-anthropic")])
    reg = ProviderRegistry()
    reg.register(_provider_class("anthropic", p_anthropic))
    svc = LLMService(registry=reg, config_repo=FakeConfigRepo({}))
    assert await svc.complete(system="s", messages=[]) == "default-anthropic"


async def test_resolution_unconfigured_selection_falls_back_and_logs(caplog):
    p_unconfigured = FakeProvider([_text_response("should-not-run")])
    p_configured = FakeProvider([_text_response("fallback-ran")])
    reg = ProviderRegistry()
    # anthropic (configured, built-ins-first) registered before the picked one.
    reg.register(_provider_class("anthropic", p_configured, configured=True))
    reg.register(_provider_class("plugin_x", p_unconfigured, configured=False))
    svc = LLMService(
        registry=reg,
        config_repo=FakeConfigRepo({"llm_provider": "plugin_x"}),
    )
    with caplog.at_level(logging.ERROR, logger="mira.llm.service"):
        result = await svc.complete(system="s", messages=[])
    assert result == "fallback-ran"
    assert len(p_unconfigured.requests) == 0
    assert any("plugin_x" in r.message for r in caplog.records)


async def test_resolution_unknown_selection_falls_back():
    p_configured = FakeProvider([_text_response("fallback")])
    reg = ProviderRegistry()
    reg.register(_provider_class("anthropic", p_configured))
    svc = LLMService(
        registry=reg,
        config_repo=FakeConfigRepo({"llm_provider": "ghost_provider"}),
    )
    assert await svc.complete(system="s", messages=[]) == "fallback"


async def test_resolution_raises_when_no_provider_configured():
    reg = ProviderRegistry()
    reg.register(_provider_class("anthropic", FakeProvider([]), configured=False))
    svc = LLMService(registry=reg, config_repo=FakeConfigRepo({}))
    with pytest.raises(LLMProviderError) as exc_info:
        await svc.complete(system="s", messages=[])
    assert "ANTHROPIC_API_KEY" in str(exc_info.value)


# ---------------------------------------------------------------------------
# Model-tier resolution
# ---------------------------------------------------------------------------


class _TierProvider(LLMProvider):
    """Registrable provider with a fast/balanced/best tier map; records requests."""

    name = "tierprov"
    display_name = "Tier Prov"
    default_model = "balanced-model"
    MODEL_TIERS = {
        "fast": "fast-model",
        "balanced": "balanced-model",
        "best": "best-model",
    }

    def __init__(self) -> None:
        self.requests: list[LLMRequest] = []

    @classmethod
    def is_configured(cls) -> bool:
        return True

    @classmethod
    def create(cls) -> "LLMProvider":
        return cls()

    async def generate(self, request, *, on_delta=None) -> LLMResponse:
        self.requests.append(request)
        return _text_response("ok", model=request.model)


class _PinnedProvider(_TierProvider):
    """Same tiers, but carrying its own exact-model pin (an env override)."""

    name = "pinnedprov"
    display_name = "Pinned Prov"

    def __init__(self) -> None:
        super().__init__()
        self._model_pin = "pinned-exact"


def _tier_service(tier_value=None):
    reg = ProviderRegistry()
    reg.register(_TierProvider)
    config = {"llm_model_tier": tier_value} if tier_value is not None else {}
    svc = LLMService(registry=reg, config_repo=FakeConfigRepo(config))
    return svc, reg


async def test_tier_defaults_to_balanced_when_unset():
    svc, reg = _tier_service()
    await svc.complete(system="s", messages=[])
    assert reg.get("tierprov").requests[0].model == "balanced-model"


async def test_tier_best_selects_best_model():
    svc, reg = _tier_service("best")
    await svc.complete(system="s", messages=[])
    assert reg.get("tierprov").requests[0].model == "best-model"


async def test_tier_fast_selects_fast_model():
    svc, reg = _tier_service("fast")
    await svc.complete(system="s", messages=[])
    assert reg.get("tierprov").requests[0].model == "fast-model"


async def test_unknown_tier_falls_back_to_balanced():
    svc, reg = _tier_service("turbo")
    await svc.complete(system="s", messages=[])
    assert reg.get("tierprov").requests[0].model == "balanced-model"


async def test_current_model_reports_resolved_tier_model():
    svc, _ = _tier_service("best")
    assert await svc.current_model() == "best-model"


async def test_service_takes_no_cross_provider_model_pin():
    """The service must not carry a provider-agnostic exact-model pin.

    A deployment-wide pin survives an in-app provider switch and then sends one
    vendor's model id to another vendor's API (400 model_not_found). Exact-model
    pins belong to the provider that owns the id (e.g. MIRA_ANTHROPIC_MODEL).
    """
    reg = ProviderRegistry()
    reg.register(_TierProvider)
    with pytest.raises(TypeError):
        LLMService(
            registry=reg, model="pinned-exact",
            config_repo=FakeConfigRepo({"llm_model_tier": "best"}),
        )


async def test_provider_model_pin_survives_a_provider_switch():
    """A provider's own pin applies only while that provider is selected."""
    reg = ProviderRegistry()
    reg.register(_TierProvider)
    reg.register(_PinnedProvider)
    svc = LLMService(
        registry=reg,
        config_repo=FakeConfigRepo({"llm_provider": "pinnedprov", "llm_model_tier": "best"}),
    )
    assert await svc.current_model() == "pinned-exact"

    svc = LLMService(
        registry=reg,
        config_repo=FakeConfigRepo({"llm_provider": "tierprov", "llm_model_tier": "best"}),
    )
    assert await svc.current_model() == "best-model"


async def test_per_call_model_arg_beats_tier():
    svc, reg = _tier_service("best")
    await svc.complete(system="s", messages=[], model="call-override")
    assert reg.get("tierprov").requests[0].model == "call-override"


# ---------------------------------------------------------------------------
# Reasoning effort: the deployment-wide pin (default) and, behind the
# REASONING_EFFORT_ENABLED flag, the dormant config-driven resolution.
# ---------------------------------------------------------------------------


@pytest.fixture
def reasoning_enabled(monkeypatch):
    """Re-enable the config-driven reasoning control for one test.

    The control ships pinned off; these tests keep its resolution logic covered
    so reactivating the flag is not a leap of faith.
    """
    monkeypatch.setattr(llm_base, "REASONING_EFFORT_ENABLED", True)


async def test_reasoning_pinned_off_by_default():
    """Shipped state: every call forces effort off, whatever the config says."""
    svc, provider = _service([_text_response("ok")], config={})
    await svc.complete(system="s", messages=[])
    assert provider.requests[0].reasoning_effort == "none"


async def test_reasoning_pin_overrides_a_stale_config_row():
    # An existing deployment may carry llm_reasoning_effort='high' from before
    # the control was withdrawn; the pin must win or reasoning silently stays on
    # with no UI left to turn it off.
    svc, provider = _service([_text_response("ok")], config={"llm_reasoning_effort": "high"})
    await svc.complete(system="s", messages=[])
    assert provider.requests[0].reasoning_effort == "none"


async def test_reasoning_pin_applied_across_the_tool_loop():
    svc, provider = _service(
        [_tool_use_response("tu-1", "t", {}), _text_response("done")],
        config={"llm_reasoning_effort": "high", "tool_use_loop_cap": "20"},
    )

    async def executor(name, tool_input):
        return "r"

    await svc.complete_with_tools(
        system="s",
        messages=[{"role": "user", "content": "go"}],
        tools=[{"name": "t", "description": "x", "input_schema": {}}],
        tool_executor=executor,
    )
    assert [r.reasoning_effort for r in provider.requests] == ["none", "none"]


async def test_reasoning_effort_defaults_to_none_when_unset(reasoning_enabled):
    svc, provider = _service([_text_response("ok")], config={})
    await svc.complete(system="s", messages=[])
    assert provider.requests[0].reasoning_effort is None


async def test_reasoning_effort_default_value_resolves_to_none(reasoning_enabled):
    # The sentinel "default" means "use the model's own default" — the service
    # passes None so providers omit the reasoning param entirely.
    svc, provider = _service([_text_response("ok")], config={"llm_reasoning_effort": "default"})
    await svc.complete(system="s", messages=[])
    assert provider.requests[0].reasoning_effort is None


async def test_reasoning_effort_explicit_level_passed_through(reasoning_enabled):
    svc, provider = _service([_text_response("ok")], config={"llm_reasoning_effort": "low"})
    await svc.complete(system="s", messages=[])
    assert provider.requests[0].reasoning_effort == "low"


async def test_reasoning_effort_unknown_value_falls_back_to_none(reasoning_enabled):
    svc, provider = _service([_text_response("ok")], config={"llm_reasoning_effort": "ludicrous"})
    await svc.complete(system="s", messages=[])
    assert provider.requests[0].reasoning_effort is None


async def test_reasoning_effort_none_without_config_repo(reasoning_enabled):
    svc, provider = _service([_text_response("ok")])  # no config repo
    await svc.complete(system="s", messages=[])
    assert provider.requests[0].reasoning_effort is None


async def test_reasoning_effort_applied_in_tool_loop(reasoning_enabled):
    svc, provider = _service(
        [_tool_use_response("tu-1", "t", {}), _text_response("done")],
        config={"llm_reasoning_effort": "high", "tool_use_loop_cap": "20"},
    )

    async def executor(name, tool_input):
        return "r"

    await svc.complete_with_tools(
        system="s",
        messages=[{"role": "user", "content": "go"}],
        tools=[{"name": "t", "description": "x", "input_schema": {}}],
        tool_executor=executor,
    )
    assert [r.reasoning_effort for r in provider.requests] == ["high", "high"]


async def test_minimal_is_not_an_offered_level():
    """gpt-5.6 rejects 'minimal' with a 400; it must not be selectable."""
    assert "minimal" not in llm_base.REASONING_EFFORT_LEVELS
    assert "none" in llm_base.REASONING_EFFORT_LEVELS


async def test_resolution_once_per_call_across_tool_loop():
    """A config flip mid-tool-loop must not switch providers between iterations."""
    p1 = FakeProvider([
        _tool_use_response("tu-1", "do_thing", {}),
        _text_response("p1 finished"),
    ])
    p2 = FakeProvider([_text_response("p2 should never run")])
    reg = ProviderRegistry()
    reg.register(_provider_class("p1", p1))
    reg.register(_provider_class("p2", p2))
    # llm_provider reads "p1" first (resolution) then "p2" (a later cap re-check
    # read) — resolution must have latched p1 for the whole loop.
    svc = LLMService(
        registry=reg,
        config_repo=MutatingConfigRepo(
            ["p1", "p2", "p2", "p2"],
            other={"tool_use_loop_cap": "20"},
        ),
    )

    async def executor(name, tool_input):
        return "result"

    result = await svc.complete_with_tools(
        system="s",
        messages=[{"role": "user", "content": "go"}],
        tools=[{"name": "do_thing", "description": "x", "input_schema": {}}],
        tool_executor=executor,
    )
    assert result == "p1 finished"
    assert len(p1.requests) == 2
    assert len(p2.requests) == 0


async def test_directly_injected_provider_ignores_registry_path():
    """No registry ⇒ the injected provider is always used (test/single path)."""
    svc, provider = _service([_text_response("direct")])
    assert await svc.complete(system="s", messages=[]) == "direct"
    assert len(provider.requests) == 1


# ---------------------------------------------------------------------------
# Call identity (conv_id / user_id -> LLMRequest, for provider routing hints)
# ---------------------------------------------------------------------------


async def test_complete_threads_call_identity_onto_the_request():
    svc, provider = _service([_text_response("ok")])
    await svc.complete(system="s", messages=[], conv_id="office_hours-3-0", user_id=9)
    assert provider.requests[0].conv_id == "office_hours-3-0"
    assert provider.requests[0].user_id == 9


async def test_call_identity_defaults_to_none():
    svc, provider = _service([_text_response("ok")])
    await svc.complete(system="s", messages=[])
    assert provider.requests[0].conv_id is None
    assert provider.requests[0].user_id is None


async def test_tool_loop_keeps_call_identity_on_every_iteration():
    """Every iteration shares one prefix, so all must carry the same cache key."""
    svc, provider = _service(
        [_tool_use_response("tu-1", "t", {}), _text_response("done")],
        config={"tool_use_loop_cap": "20"},
    )

    async def executor(name, tool_input):
        return "r"

    await svc.complete_with_tools(
        system="s",
        messages=[{"role": "user", "content": "go"}],
        tools=[{"name": "t", "description": "x", "input_schema": {}}],
        tool_executor=executor,
        conv_id="pair-5-nav",
        user_id=4,
    )
    assert [r.conv_id for r in provider.requests] == ["pair-5-nav", "pair-5-nav"]
    assert [r.user_id for r in provider.requests] == [4, 4]


# ---------------------------------------------------------------------------
# Batch submission (LLMService owns provider resolution + the job row)
# ---------------------------------------------------------------------------


class _RecordingBatchRepo:
    def __init__(self) -> None:
        self.created: list[dict] = []

    async def create(self, **kwargs):
        self.created.append(kwargs)


class _BatchProvider(FakeProvider):
    SUPPORTS_BATCH = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.submitted: list[list] = []

    async def submit_batch(self, items):
        self.submitted.append(items)
        return "batch-xyz"


async def test_batch_supported_reflects_the_active_provider():
    svc, provider = _service([_text_response("ok")])
    assert await svc.batch_supported() is False

    svc2, _ = _service([_text_response("ok")], provider_cls=_BatchProvider)
    assert await svc2.batch_supported() is True


async def test_submit_batch_builds_requests_and_records_the_job():
    svc, provider = _service([_text_response("ok")], provider_cls=_BatchProvider)
    repo = _RecordingBatchRepo()
    svc._batch_repo = repo

    batch_id = await svc.submit_batch(
        kind="session_summary",
        items=[("conv-a", {"system": "sys-a", "messages": [], "user_id": 3})],
        payload={"conv-a": {"conv_id": "conv-a"}},
    )

    assert batch_id == "batch-xyz"
    submitted = provider.submitted[0]
    assert [item.custom_id for item in submitted] == ["conv-a"]
    assert submitted[0].request.system == "sys-a"
    assert submitted[0].request.user_id == 3
    job = repo.created[0]
    assert job["batch_id"] == "batch-xyz"
    assert job["kind"] == "session_summary"
    assert job["item_count"] == 1
    assert job["payload"] == {"conv-a": {"conv_id": "conv-a"}}


async def test_submit_batch_raises_when_provider_cannot_batch():
    svc, _ = _service([_text_response("ok")])
    svc._batch_repo = _RecordingBatchRepo()
    with pytest.raises(BatchNotSupportedError):
        await svc.submit_batch(
            kind="session_summary",
            items=[("a", {"system": "s", "messages": []})],
            payload={},
        )


async def test_submit_batch_resolves_the_model_like_a_live_call():
    """A batched call must land on the same model a live call would, or results
    would differ from the un-batched path for no visible reason."""
    svc, provider = _service([_text_response("ok")], provider_cls=_BatchProvider)
    svc._batch_repo = _RecordingBatchRepo()
    await svc.submit_batch(
        kind="k", items=[("a", {"system": "s", "messages": []})], payload={}
    )
    await svc.complete(system="s", messages=[])
    assert provider.submitted[0][0].request.model == provider.requests[0].model


async def test_submit_batch_honours_a_per_item_model_and_max_tokens():
    svc, provider = _service([_text_response("ok")], provider_cls=_BatchProvider)
    svc._batch_repo = _RecordingBatchRepo()
    await svc.submit_batch(
        kind="k",
        items=[("a", {"system": "s", "messages": [], "model": "pinned", "max_tokens": 512})],
        payload={},
    )
    request = provider.submitted[0][0].request
    assert request.model == "pinned"
    assert request.max_tokens == 512


# ---------------------------------------------------------------------------
# Batch usage attribution (results arrive hours later, priced at batch rates)
# ---------------------------------------------------------------------------


async def test_submit_batch_records_who_to_bill_for_each_item():
    """The tokens are only known when results land, by which time the live
    request is long gone — so the attribution is stored with the job."""
    svc, _ = _service([_text_response("ok")], provider_cls=_BatchProvider)
    repo = _RecordingBatchRepo()
    svc._batch_repo = repo

    await svc.submit_batch(
        kind="session_summary",
        items=[
            ("conv-a", {"system": "s", "messages": [], "user_id": 7, "label": "pipeline:x"}),
            ("conv-b", {"system": "s", "messages": []}),
        ],
        payload={},
    )

    assert repo.created[0]["item_meta"] == {
        "conv-a": {"user_id": 7, "label": "pipeline:x"},
        "conv-b": {"user_id": None, "label": ""},
    }


class _Job:
    def __init__(self, item_meta) -> None:
        self.batch_id = "b-1"
        self.item_meta = item_meta


async def test_record_batch_usage_bills_each_item_to_its_student():
    usage_repo = RecordingUsageRepo()
    svc, _ = _service([_text_response("ok")], usage_repo=usage_repo)

    await svc.record_batch_usage(
        _Job({"conv-a": {"user_id": 7, "label": "pipeline:x"}}),
        [BatchResult(custom_id="conv-a", response=_text_response("done", input_tokens=90, output_tokens=20))],
    )

    assert usage_repo.increments == [(7, "claude-test", 90, 20, 0, 0, "pipeline:x", True)]


async def test_record_batch_usage_marks_the_row_as_batch():
    """Batch tokens bill at the batch rates, so the row must say so."""
    usage_repo = RecordingUsageRepo()
    svc, _ = _service([_text_response("ok")], usage_repo=usage_repo)

    await svc.record_batch_usage(
        _Job({"a": {"user_id": 1, "label": ""}}),
        [BatchResult(custom_id="a", response=_text_response("done"))],
    )

    assert usage_repo.increments[0][-1] is True


async def test_record_batch_usage_skips_failed_and_unknown_items():
    usage_repo = RecordingUsageRepo()
    svc, _ = _service([_text_response("ok")], usage_repo=usage_repo)

    await svc.record_batch_usage(
        _Job({"a": {"user_id": 1, "label": ""}}),
        [
            BatchResult(custom_id="a", error="item blew up"),
            BatchResult(custom_id="ghost", response=_text_response("done")),
        ],
    )

    assert usage_repo.increments == []
