"""MIRA policy layer over an ``LLMProvider``.

``LLMService`` is the object injected everywhere as ``llm``. It owns everything
that is *not* API transport: spend-limit enforcement, per-user usage recording
and tracing, config-driven defaults, the tool-use loop with its callbacks, and
the ``max_tokens`` truncation signal. The actual model call is delegated to a
provider via ``generate(LLMRequest) -> LLMResponse``.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from .base import (
    DEFAULT_MODEL_TIER,
    BatchNotSupportedError,
    BatchRequestItem,
    DEFAULT_REASONING_EFFORT,
    MODEL_TIER_NAMES,
    REASONING_EFFORT_LEVELS,
    SpendLimitExceededError,
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    MaxTokensExceededError,
    pinned_reasoning_effort,
)
from ..usage.periods import now_utc, resolve_usage_timezone, usage_date
from ..usage.spend_limit import compute_period_spend
from .request_logger import trace_llm_call

if TYPE_CHECKING:
    from ..storage.batch_repository import BatchJobRepository
    from ..storage.config_repository import ConfigRepository
    from ..storage.usage_repository import UsageRepository
    from .registry import ProviderRegistry

# System-config key holding the deployment-wide active provider name.
PROVIDER_CONFIG_KEY = "llm_provider"
DEFAULT_PROVIDER_NAME = "anthropic"

# System-config key holding the deployment-wide model quality tier. One tier
# (fast/balanced/best) governs every LLM call; the active provider maps it to a
# concrete model id (see LLMProvider.model_for_tier).
MODEL_TIER_CONFIG_KEY = "llm_model_tier"

# System-config key holding the deployment-wide reasoning effort. One value
# governs every LLM call; providers with reasoning control apply it (see
# LLMRequest.reasoning_effort). The "default" sentinel resolves to None.
REASONING_EFFORT_CONFIG_KEY = "llm_reasoning_effort"

logger = logging.getLogger(__name__)

MAX_TOOL_ITERATIONS_DEFAULT = 20

# High enough to prevent truncation in practice across haiku/sonnet/opus models.
# Responses must never be truncated mid-token when using structured JSON output.
DEFAULT_MAX_TOKENS = 8096


def _content_char_count(content: object) -> int:
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(_content_char_count(item) for item in content)
    if isinstance(content, dict):
        if "text" in content:
            return _content_char_count(content["text"])
        if "content" in content:
            return _content_char_count(content["content"])
    return 0


def _messages_char_count(messages: list[dict]) -> int:
    return sum(_content_char_count(message.get("content")) for message in messages)


def _system_char_count(system: str | list[dict] | None) -> int:
    return _content_char_count(system)


class LLMService:
    """Provider-agnostic LLM entry point used by every MIRA service."""

    def __init__(
        self,
        *,
        provider: LLMProvider | None = None,
        registry: "ProviderRegistry | None" = None,
        env_provider: str | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        config_repo: "ConfigRepository | None" = None,
        usage_repo: "UsageRepository | None" = None,
        batch_repo: "BatchJobRepository | None" = None,
        course_repo=None,
        latency_recorder=None,
    ) -> None:
        if provider is None and registry is None:
            raise ValueError("LLMService requires either a provider or a registry")
        self._provider = provider
        self._registry = registry
        self._env_provider = env_provider
        self._max_tokens = max_tokens
        self._config_repo = config_repo
        self._usage_repo = usage_repo
        self._batch_repo = batch_repo
        # Only ever read for the usage timezone's default (the course run's own
        # zone); the service does nothing else with course state.
        self._course_repo = course_repo
        self._latency = latency_recorder

    # ---- Provider resolution -----------------------------------------------

    async def _resolve_provider(self) -> LLMProvider:
        """Pick the active provider for this call.

        With no registry, the directly-injected provider is always used (the
        test/single-provider path). With a registry, the name is resolved
        **once per public call** — config repo ``llm_provider`` → env
        ``MIRA_LLM_PROVIDER`` → ``"anthropic"`` — and validated. If the selected
        name is unknown or unconfigured (a plugin was removed, or env changed
        under a stale config row), log an ERROR and fall back to the first
        configured registered provider; if none is configured, raise.
        """
        if self._registry is None:
            assert self._provider is not None  # guaranteed by __init__
            return self._provider

        name: str | None = None
        if self._config_repo is not None:
            name = await self._config_repo.get(PROVIDER_CONFIG_KEY)
        if not name:
            name = self._env_provider
        if not name:
            name = DEFAULT_PROVIDER_NAME

        if self._registry.is_registered(name) and self._registry.is_configured(name):
            return self._registry.get(name)

        fallback = self._registry.first_configured()
        if fallback is None:
            raise LLMProviderError(
                "No LLM provider is configured. Set the API-key environment "
                "variable for a registered provider (e.g. ANTHROPIC_API_KEY) "
                "and restart the server."
            )
        logger.error(
            "selected LLM provider %r is unknown or not configured; "
            "falling back to first configured provider %r",
            name,
            fallback,
        )
        return self._registry.get(fallback)

    # ---- Model resolution --------------------------------------------------

    async def _resolve_tier(self) -> str:
        """The active model quality tier (config ``llm_model_tier``).

        One tier governs every call deployment-wide. An unset or unrecognized
        value falls back to ``balanced``.
        """
        if self._config_repo is None:
            return DEFAULT_MODEL_TIER
        value = await self._config_repo.get(MODEL_TIER_CONFIG_KEY)
        return value if value in MODEL_TIER_NAMES else DEFAULT_MODEL_TIER

    async def _resolve_reasoning_effort(self) -> str | None:
        """The active reasoning effort (config ``llm_reasoning_effort``).

        Returns a concrete level (``none``/``low``/``medium``/``high``/
        ``xhigh``/``max``) or ``None`` when unset, set to the ``default``
        sentinel, or unrecognized — ``None`` means "send no reasoning param, use
        the model's own default".

        While the deployment-wide pin is active (the shipped state) the config
        row is not consulted at all and the pinned effort is returned; see
        ``pinned_reasoning_effort``.
        """
        pinned = pinned_reasoning_effort()
        if pinned is not None:
            return pinned
        if self._config_repo is None:
            return None
        value = await self._config_repo.get(REASONING_EFFORT_CONFIG_KEY)
        if value not in REASONING_EFFORT_LEVELS or value == DEFAULT_REASONING_EFFORT:
            return None
        return value

    async def _resolve_model(self, provider: LLMProvider) -> str:
        """Concrete model for a call: the active tier, on the active provider.

        The service holds no exact-model pin of its own: a model id is only ever
        meaningful to the provider that owns it, so a deployment-wide pin would
        outlive an in-app provider switch and send (say) a Claude id to OpenAI.
        Pins therefore live on the provider (``model_for_tier`` honours an env
        override such as ``MIRA_ANTHROPIC_MODEL``), and a single call can still
        override the model explicitly via the ``model`` argument.
        """
        return provider.model_for_tier(await self._resolve_tier())

    async def current_model(self) -> str:
        """Resolve the concrete model a call would use right now.

        For call sites (e.g. background pipelines) that need the model id up
        front — to record it alongside their own audit rows — before invoking
        ``complete``. Interactive callers can just omit ``model`` and let the
        service resolve the tier internally.
        """
        return await self._resolve_model(await self._resolve_provider())

    def _log_error(
        self,
        exc: LLMProviderError,
        *,
        operation: str,
        model: str,
        max_tokens: int,
        system: str | list[dict] | None,
        messages: list[dict],
        output_config: dict | None,
        cache: bool,
        user_id: int | None,
        label: str,
        tools_count: int | None = None,
        iteration: int | None = None,
    ) -> None:
        logger.error(
            "LLM API request failed operation=%s label=%s user_id=%s "
            "model=%s status=%s request_id=%s error_type=%s error_message=%s "
            "cache=%s output_config=%s max_tokens=%d messages=%d message_chars=%d "
            "system_chars=%d tools=%s iteration=%s",
            operation,
            label or "(unlabeled)",
            user_id,
            model,
            exc.status_code,
            exc.request_id,
            exc.error_type,
            str(exc),
            cache,
            output_config is not None,
            max_tokens,
            len(messages),
            _messages_char_count(messages),
            _system_char_count(system),
            tools_count,
            iteration,
        )

    # ---- Config helpers ----------------------------------------------------

    async def _get_config_int(self, key: str, default: int) -> int:
        if self._config_repo is None:
            return default
        val = await self._config_repo.get(key)
        if val is None:
            return default
        try:
            return int(val)
        except ValueError:
            return default

    # ---- Usage helpers (Layer C) -------------------------------------------

    async def _is_over_spend_limit(self, user_id: int) -> bool:
        """Whether this student has spent their day's (or week's) budget.

        Priced from the manager's own rate card, so raising the limit or
        re-pricing a model takes effect on the very next call — no restart, and
        no token budget standing in for a dollar figure.
        """
        if self._usage_repo is None:
            return False
        spend = await compute_period_spend(
            user_id=user_id,
            usage_repo=self._usage_repo,
            config_repo=self._config_repo,
            course_repo=self._course_repo,
        )
        return spend.over_limit

    def _timed_delta(self, on_delta, timings: dict):
        """Wrap the caller's stream callback so the first token stamps itself.

        Time to first token is the number a student actually feels, and it is
        only observable here — the provider hands deltas straight through, and by
        the time `generate` returns the moment has passed. Wrapping costs one
        dict lookup per delta and leaves the caller's callback untouched.

        Returns ``None`` when the caller passed none, so a non-streaming pipeline
        call still goes down the provider's non-streaming path.
        """
        if on_delta is None:
            return None

        async def _wrapped(text: str) -> None:
            timings.setdefault("first_token", time.monotonic())
            await on_delta(text)

        return _wrapped

    async def _record_latency(
        self, timings: dict, started: float, label: str
    ) -> None:
        if self._latency is None:
            return
        finished = time.monotonic()
        # Label is the persona/pipeline name — the one dimension worth freezing
        # into the counter key, since "which persona is slow" is the question.
        dimension = label or "(unlabeled)"
        first_token = timings.get("first_token")
        if first_token is not None:
            await self._latency.record(
                "llm_ttft", (first_token - started) * 1000, dimension=dimension
            )
        await self._latency.record(
            "llm_total", (finished - started) * 1000, dimension=dimension
        )

    async def _record_usage(
        self,
        user_id: int | None,
        response: LLMResponse,
        label: str = "",
        request: LLMRequest | None = None,
        batch: bool = False,
    ) -> None:
        usage = response.usage
        model = response.model
        cache_read = usage.cache_read_input_tokens or 0
        cache_create = usage.cache_creation_input_tokens or 0
        # reasoning is a subset of out, logged separately so a deployment can
        # confirm the reasoning pin (see REASONING_EFFORT_ENABLED) is holding
        # without a schema change — it should read 0 while reasoning is off.
        logger.info(
            "LLM call label=%s user_id=%s model=%s in=%d out=%d cache_read=%d "
            "cache_create=%d reasoning=%d",
            label or "(unlabeled)", user_id, model,
            usage.input_tokens, usage.output_tokens, cache_read, cache_create,
            usage.reasoning_tokens or 0,
        )
        # Optional full request/response trace (no-op unless MIRA_LLM_TRACE_ENABLED).
        trace_params = None
        if request is not None:
            trace_params = {
                "model": request.model,
                "max_tokens": request.max_tokens,
                "system": request.system,
                "messages": request.messages,
                "tools": request.tools,
                "output_config": request.output_config,
                "reasoning_effort": request.reasoning_effort,
            }
        trace_llm_call(
            label=label, user_id=user_id, model=model, params=trace_params, response=response,
        )
        if self._usage_repo is None or user_id is None:
            return
        # The row's date is the student's *local* date: it is what the spend
        # limit's day and week boundaries are measured in, so it has to be
        # decided here, when the tokens are recorded.
        tz = await resolve_usage_timezone(self._config_repo, self._course_repo)
        await self._usage_repo.increment_usage(
            user_id, usage_date(now_utc(), tz), model,
            usage.input_tokens, usage.output_tokens,
            cache_read, cache_create,
            label=label,
            batch=batch,
        )

    # ---- Public API --------------------------------------------------------

    async def complete(
        self,
        *,
        system: str | list[dict] | None,
        messages: list[dict[str, str]],
        output_config: dict | None = None,
        model: str | None = None,
        max_tokens: int | None = None,
        cache: bool = False,
        user_id: int | None = None,
        conv_id: str | None = None,
        label: str = "",
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> str:
        if user_id is not None and await self._is_over_spend_limit(user_id):
            raise SpendLimitExceededError()

        provider = await self._resolve_provider()
        resolved_model = model or await self._resolve_model(provider)
        resolved_max_tokens = max_tokens or self._max_tokens
        reasoning_effort = await self._resolve_reasoning_effort()
        request = LLMRequest(
            model=resolved_model,
            max_tokens=resolved_max_tokens,
            messages=messages,
            system=system,
            output_config=output_config,
            cache=cache,
            reasoning_effort=reasoning_effort,
            conv_id=conv_id,
            user_id=user_id,
        )
        timings: dict[str, float] = {}
        started = time.monotonic()
        try:
            response = await provider.generate(
                request, on_delta=self._timed_delta(on_delta, timings)
            )
        except LLMProviderError as exc:
            self._log_error(
                exc,
                operation="complete",
                model=resolved_model,
                max_tokens=resolved_max_tokens,
                system=system,
                messages=messages,
                output_config=output_config,
                cache=cache,
                user_id=user_id,
                label=label,
            )
            raise

        await self._record_latency(timings, started, label)
        await self._record_usage(user_id, response, label, request=request)

        partial = "".join(
            block["text"] for block in response.content if block.get("type") == "text"
        )
        if response.stop_reason == "max_tokens":
            raise MaxTokensExceededError(partial)
        return partial

    async def complete_with_tools(
        self,
        *,
        system: str,
        messages: list[dict],
        tools: list[dict],
        tool_executor: Callable[[str, dict], Awaitable[str]],
        output_config: dict | None = None,
        model: str | None = None,
        max_tokens: int | None = None,
        cache: bool = False,
        user_id: int | None = None,
        conv_id: str | None = None,
        label: str = "",
        on_delta: Callable[[str], Awaitable[None]] | None = None,
        on_preamble: Callable[[str], Awaitable[None]] | None = None,
        on_tool_cycle: Callable[[list, list], Awaitable[None]] | None = None,
        on_tool_use: Callable[[str], Awaitable[None]] | None = None,
    ) -> str:
        """Complete with tool use support, executing tools until a final text response.

        With ``on_delta``, each iteration streams its text deltas through the
        callback. When an iteration turns out to request tools, its already-
        forwarded preamble text is handed to ``on_preamble`` so the caller can
        finalize and persist it as its own message; the loop then continues and
        returns only the final no-tool-use iteration's text.

        ``on_tool_cycle(tool_use_blocks, tool_results)`` is invoked once per
        tool-requesting iteration with both sides as plain dicts, so the caller
        can persist the structured turn. Replaying it on the next turn keeps the
        whole tool exchange in the cached prefix.

        ``on_tool_use(tool_name)`` is invoked once per requested tool *before* it
        executes, so the caller can surface a "using <tool>" notice while the user
        waits for the result.
        """
        max_iterations = await self._get_config_int(
            "tool_use_loop_cap", MAX_TOOL_ITERATIONS_DEFAULT
        )
        # Resolve the provider once for the whole tool loop: a mid-turn config
        # flip must not split a single tool exchange across two providers. Same
        # for reasoning effort — one value governs the whole exchange.
        provider = await self._resolve_provider()
        reasoning_effort = await self._resolve_reasoning_effort()
        msgs = list(messages)
        iterations = 0
        last_text = ""

        while True:
            if user_id is not None and await self._is_over_spend_limit(user_id):
                raise SpendLimitExceededError()

            iterations += 1
            if iterations > max_iterations:
                logger.warning("tool-use loop cap reached (%d iterations)", max_iterations)
                return (last_text or "") + "\n\n[Response truncated: tool-use loop safety limit reached]"

            resolved_model = model or await self._resolve_model(provider)
            resolved_max_tokens = max_tokens or self._max_tokens
            request = LLMRequest(
                model=resolved_model,
                max_tokens=resolved_max_tokens,
                messages=msgs,
                system=system,
                tools=tools,
                output_config=output_config,
                cache=cache,
                reasoning_effort=reasoning_effort,
                conv_id=conv_id,
                user_id=user_id,
            )
            timings: dict[str, float] = {}
            started = time.monotonic()
            try:
                response = await provider.generate(
                    request, on_delta=self._timed_delta(on_delta, timings)
                )
            except LLMProviderError as exc:
                self._log_error(
                    exc,
                    operation="complete_with_tools",
                    model=resolved_model,
                    max_tokens=resolved_max_tokens,
                    system=system,
                    messages=msgs,
                    output_config=output_config,
                    cache=cache,
                    user_id=user_id,
                    label=label,
                    tools_count=len(tools),
                    iteration=iterations,
                )
                raise

            await self._record_latency(timings, started, label)
            await self._record_usage(user_id, response, label, request=request)

            tool_use_blocks = [b for b in response.content if b.get("type") == "tool_use"]
            if not tool_use_blocks:
                final_text = "".join(
                    b["text"] for b in response.content if b.get("type") == "text"
                )
                if response.stop_reason == "max_tokens":
                    raise MaxTokensExceededError(final_text)
                return final_text

            last_text = "".join(
                b["text"] for b in response.content if b.get("type") == "text"
            )
            if last_text and on_preamble is not None:
                await on_preamble(last_text)

            if on_tool_use is not None:
                for block in tool_use_blocks:
                    await on_tool_use(block["name"])

            tool_results = []
            for block in tool_use_blocks:
                result = await tool_executor(block["name"], block["input"])
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block["id"],
                    "content": result,
                })

            if on_tool_cycle is not None:
                # response.content blocks are already plain dicts (each produced
                # by the provider via model_dump), so the persisted/replayed shape
                # is byte-identical to the old model_dump(mode="json") output.
                await on_tool_cycle(tool_use_blocks, tool_results)

            msgs.append({"role": "assistant", "content": response.content})
            msgs.append({"role": "user", "content": tool_results})

    # ---- Batch (deferred) --------------------------------------------------

    async def batch_supported(self) -> bool:
        """Whether the active provider can accept deferred batch work."""
        provider = await self._resolve_provider()
        return bool(getattr(provider, "SUPPORTS_BATCH", False))

    async def submit_batch(
        self,
        *,
        kind: str,
        items: list[tuple[str, dict]],
        payload: dict,
    ) -> str:
        """Queue ``items`` for deferred execution and record the job.

        Each item is ``(custom_id, kwargs)`` where ``kwargs`` are the same
        arguments ``complete`` takes, so a batched call resolves its provider,
        model and reasoning effort exactly as the live path would — batching must
        change only *when* the answer arrives.

        ``payload`` is caller context stored alongside the job (keyed by
        ``custom_id``) and handed back when results are applied. Returns the
        provider's batch id.
        """
        if self._batch_repo is None:
            raise RuntimeError("submit_batch requires a batch repository")
        provider = await self._resolve_provider()
        if not getattr(provider, "SUPPORTS_BATCH", False):
            raise BatchNotSupportedError(
                f"active provider {provider.name!r} has no batch API"
            )
        reasoning_effort = await self._resolve_reasoning_effort()
        default_model = await self._resolve_model(provider)

        batch_items: list[BatchRequestItem] = []
        # Who to bill for each item. The tokens are only known when results land
        # — hours later, in a different process — by which time the caller's
        # kwargs are gone, so the attribution travels with the job row.
        item_meta: dict[str, dict] = {}
        for custom_id, kwargs in items:
            item_meta[custom_id] = {
                "user_id": kwargs.get("user_id"),
                "label": kwargs.get("label", ""),
            }
            batch_items.append(
                BatchRequestItem(
                    custom_id=custom_id,
                    request=LLMRequest(
                        model=kwargs.get("model") or default_model,
                        max_tokens=kwargs.get("max_tokens") or self._max_tokens,
                        messages=kwargs.get("messages") or [],
                        system=kwargs.get("system"),
                        tools=kwargs.get("tools"),
                        output_config=kwargs.get("output_config"),
                        # Pipeline workers do not use the cache hint (see the
                        # prompt-caching convention in backend/CLAUDE.md).
                        cache=bool(kwargs.get("cache", False)),
                        reasoning_effort=reasoning_effort,
                        conv_id=kwargs.get("conv_id"),
                        user_id=kwargs.get("user_id"),
                    ),
                )
            )

        batch_id = await provider.submit_batch(batch_items)
        await self._batch_repo.create(
            batch_id=batch_id,
            provider=provider.name,
            kind=kind,
            payload=payload,
            item_count=len(batch_items),
            item_meta=item_meta,
        )
        logger.info(
            "submitted batch %s kind=%s items=%d provider=%s",
            batch_id, kind, len(batch_items), provider.name,
        )
        return batch_id

    async def record_batch_usage(self, job, results: list) -> None:
        """Attribute a finished batch's tokens to the students who queued it.

        Batched work is billed at the provider's batch rates, so the rows are
        written with ``batch=True`` and priced apart from live usage. Called by
        the poller once results are safely applied — recording earlier would
        double-bill every item if the write-back had to be retried.
        """
        if self._usage_repo is None:
            return
        meta = getattr(job, "item_meta", None) or {}
        for result in results:
            if not result.succeeded:
                continue
            item = meta.get(result.custom_id)
            if item is None:
                # An id we never submitted: nothing to bill it to.
                logger.warning(
                    "batch %s returned unattributable custom_id %r; usage not recorded",
                    getattr(job, "batch_id", "?"), result.custom_id,
                )
                continue
            await self._record_usage(
                item.get("user_id"),
                result.response,
                item.get("label", ""),
                batch=True,
            )
