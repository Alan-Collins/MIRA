"""Async Anthropic SDK wrapper — non-blocking inside the async handler."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from anthropic import APIError, AsyncAnthropic

from .request_logger import trace_llm_call

if TYPE_CHECKING:
    from ..storage.config_repository import ConfigRepository
    from ..storage.usage_repository import UsageRepository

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


_EPHEMERAL = {"type": "ephemeral"}


def _system_with_cache(system: str | list[dict] | None) -> str | list[dict] | None:
    """Return ``system`` as a block list with a cache breakpoint on its last block.

    Marking the end of the system prompt caches the stable ``tools + system``
    prefix (render order is tools → system → messages), so it is reused every
    turn regardless of tool use. A plain string is wrapped into one text block.
    """
    if system is None:
        return None
    if isinstance(system, str):
        return [{"type": "text", "text": system, "cache_control": _EPHEMERAL}]
    blocks = [dict(b) for b in system]
    if blocks:
        blocks[-1] = {**blocks[-1], "cache_control": _EPHEMERAL}
    return blocks


def _messages_with_cache(messages: list[dict]) -> list[dict]:
    """Copy ``messages`` with a cache breakpoint on the last block of the
    second-to-last message.

    Anchoring on ``messages[-2]`` (not the final turn) keeps the volatile last
    user turn — which carries the per-request ``<session_context>`` — out of the
    cached prefix, so the conversation history caches incrementally across turns.
    Skips messages whose content is neither a string nor a list of dict blocks
    (e.g. raw SDK ``tool_use`` objects mid-loop); the system breakpoint still
    covers the bulk in that case.
    """
    if len(messages) < 2:
        return messages
    out = [dict(m) for m in messages]
    target = out[-2]
    content = target.get("content")
    if isinstance(content, str):
        target["content"] = [
            {"type": "text", "text": content, "cache_control": _EPHEMERAL}
        ]
    elif isinstance(content, list) and content and isinstance(content[-1], dict):
        new_content = list(content)
        new_content[-1] = {**content[-1], "cache_control": _EPHEMERAL}
        target["content"] = new_content
    return out


def _system_char_count(system: str | list[dict] | None) -> int:
    return _content_char_count(system)


def _error_body_field(exc: APIError, key: str) -> object | None:
    body = getattr(exc, "body", None)
    if not isinstance(body, dict):
        return None
    error = body.get("error")
    if not isinstance(error, dict):
        return None
    return error.get(key)


class DailyCapExceededError(Exception):
    """Raised when a user has exhausted their daily token budget."""


class MaxTokensExceededError(Exception):
    """Raised when the API response was cut short by the max_tokens limit."""

    def __init__(self, partial_text: str) -> None:
        super().__init__("Response truncated: stop_reason was max_tokens")
        self.partial_text = partial_text


class AnthropicClient:
    """Thin wrapper over ``AsyncAnthropic.messages.create``.

    ``prefill`` injects an assistant-role seed as the last message so the model
    continues from it; the returned text is prepended with the seed so the
    caller gets back a complete, well-formed string.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        config_repo: "ConfigRepository | None" = None,
        usage_repo: "UsageRepository | None" = None,
    ) -> None:
        self._client = AsyncAnthropic(api_key=api_key)
        self._model = model
        self._max_tokens = max_tokens
        self._config_repo = config_repo
        self._usage_repo = usage_repo

    def _log_api_error(
        self,
        exc: APIError,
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
        body = getattr(exc, "body", None)
        request_id = None
        if isinstance(body, dict):
            request_id = body.get("request_id")
        status = getattr(exc, "status_code", None)
        error_type = _error_body_field(exc, "type") or getattr(exc, "type", None)
        error_message = _error_body_field(exc, "message")
        logger.error(
            "Anthropic API request failed operation=%s label=%s user_id=%s "
            "model=%s status=%s request_id=%s error_type=%s error_message=%s "
            "cache=%s output_config=%s max_tokens=%d messages=%d message_chars=%d "
            "system_chars=%d tools=%s iteration=%s",
            operation,
            label or "(unlabeled)",
            user_id,
            model,
            status,
            request_id,
            error_type,
            error_message,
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

    async def _get_config_float(self, key: str, default: float) -> float:
        if self._config_repo is None:
            return default
        val = await self._config_repo.get(key)
        if val is None:
            return default
        try:
            return float(val)
        except ValueError:
            return default

    # ---- Usage helpers (Layer C) -------------------------------------------

    async def _is_over_cap(self, user_id: int) -> bool:
        if self._usage_repo is None:
            return False
        today = datetime.now(timezone.utc).date().isoformat()
        cache_read_weight = await self._get_config_float("cap_cache_read_weight", 0.10)
        cache_creation_weight = await self._get_config_float("cap_cache_creation_weight", 1.25)
        effective_input, out = await self._usage_repo.get_effective_input_usage(
            user_id, today,
            cache_read_weight=cache_read_weight,
            cache_creation_weight=cache_creation_weight,
        )
        input_cap = await self._get_config_int("daily_input_token_cap", 200_000)
        output_cap = await self._get_config_int("daily_output_token_cap", 50_000)
        return effective_input >= input_cap or out >= output_cap

    async def _record_usage(
        self,
        user_id: int | None,
        response: object,
        label: str = "",
        params: dict | None = None,
    ) -> None:
        usage = response.usage  # type: ignore[attr-defined]
        model = getattr(response, "model", self._model)
        cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
        cache_create = getattr(usage, "cache_creation_input_tokens", 0) or 0
        logger.info(
            "LLM call label=%s user_id=%s model=%s in=%d out=%d cache_read=%d cache_create=%d",
            label or "(unlabeled)", user_id, model,
            usage.input_tokens, usage.output_tokens, cache_read, cache_create,
        )
        # Optional full request/response trace (no-op unless MIRA_LLM_TRACE_ENABLED).
        trace_llm_call(
            label=label, user_id=user_id, model=model, params=params, response=response,
        )
        if self._usage_repo is None or user_id is None:
            return
        today = datetime.now(timezone.utc).date().isoformat()
        await self._usage_repo.increment_usage(
            user_id, today, model,
            usage.input_tokens, usage.output_tokens,
            cache_read, cache_create,
            label=label,
        )

    # ---- Streaming helper ----------------------------------------------------

    async def _stream_message(
        self,
        *,
        params: dict,
        on_delta: Callable[[str], Awaitable[None]],
    ) -> object:
        """Stream one message, forwarding text deltas, and return the final message.

        Deltas are forwarded optimistically until a ``tool_use`` block starts —
        from then on the message is an internal tool iteration and no further
        deltas are forwarded. Any preamble forwarded before the tool block is
        left intact for the caller to finalize via ``on_preamble``.
        """
        tool_seen = False
        async with self._client.messages.stream(**params) as stream:
            async for event in stream:
                etype = getattr(event, "type", None)
                if etype == "content_block_start" and getattr(
                    event.content_block, "type", None
                ) == "tool_use":
                    tool_seen = True
                elif (
                    etype == "content_block_delta"
                    and getattr(event.delta, "type", None) == "text_delta"
                    and not tool_seen
                ):
                    await on_delta(event.delta.text)
            return await stream.get_final_message()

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
        label: str = "",
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> str:
        if user_id is not None and await self._is_over_cap(user_id):
            raise DailyCapExceededError()

        kwargs: dict = {}
        if output_config is not None:
            kwargs["output_config"] = output_config
        # Prompt caching: an explicit breakpoint on the system prefix and on the
        # second-to-last message — never a top-level auto-breakpoint, which would
        # anchor on the volatile final turn (see _system_with_cache / _messages_with_cache).
        system_param = _system_with_cache(system) if cache else system
        messages_param = _messages_with_cache(messages) if cache else messages
        # The API rejects an explicit null system; omit the field instead.
        if system_param is not None:
            kwargs["system"] = system_param

        resolved_model = model or self._model
        resolved_max_tokens = max_tokens or self._max_tokens
        params: dict = {
            "model": resolved_model,
            "max_tokens": resolved_max_tokens,
            "messages": messages_param,
            **kwargs,
        }
        try:
            if on_delta is None:
                response = await self._client.messages.create(**params)
            else:
                response = await self._stream_message(params=params, on_delta=on_delta)
        except APIError as exc:
            self._log_api_error(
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

        await self._record_usage(user_id, response, label, params=params)

        partial = "".join(
            block.text for block in response.content if getattr(block, "type", None) == "text"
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
        tool-requesting iteration with both sides serialized as plain dicts, so
        the caller can persist the structured turn. Replaying it on the next turn
        keeps the whole tool exchange in the cached prefix.

        ``on_tool_use(tool_name)`` is invoked once per requested tool *before* it
        executes, so the caller can surface a "using <tool>" notice while the user
        waits for the result.
        """
        max_iterations = await self._get_config_int(
            "tool_use_loop_cap", MAX_TOOL_ITERATIONS_DEFAULT
        )
        kwargs: dict = {}
        if output_config is not None:
            kwargs["output_config"] = output_config
        # Prompt caching: explicit breakpoint on the static system+tools prefix
        # (computed once) plus a per-iteration breakpoint on the growing message
        # list — never a top-level auto-breakpoint.
        system_param = _system_with_cache(system) if cache else system
        msgs = list(messages)
        iterations = 0
        last_text = ""

        while True:
            if user_id is not None and await self._is_over_cap(user_id):
                raise DailyCapExceededError()

            iterations += 1
            if iterations > max_iterations:
                logger.warning("tool-use loop cap reached (%d iterations)", max_iterations)
                return (last_text or "") + "\n\n[Response truncated: tool-use loop safety limit reached]"

            resolved_model = model or self._model
            resolved_max_tokens = max_tokens or self._max_tokens
            messages_param = _messages_with_cache(msgs) if cache else msgs
            params: dict = {
                "model": resolved_model,
                "max_tokens": resolved_max_tokens,
                "system": system_param,
                "messages": messages_param,
                "tools": tools,
                **kwargs,
            }
            try:
                if on_delta is None:
                    response = await self._client.messages.create(**params)
                else:
                    response = await self._stream_message(
                        params=params,
                        on_delta=on_delta,
                    )
            except APIError as exc:
                self._log_api_error(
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

            await self._record_usage(user_id, response, label, params=params)

            tool_use_blocks = [b for b in response.content if getattr(b, "type", None) == "tool_use"]
            if not tool_use_blocks:
                final_text = "".join(
                    b.text for b in response.content if getattr(b, "type", None) == "text"
                )
                if response.stop_reason == "max_tokens":
                    raise MaxTokensExceededError(final_text)
                return final_text

            last_text = "".join(
                b.text for b in response.content if getattr(b, "type", None) == "text"
            )
            if last_text and on_preamble is not None:
                await on_preamble(last_text)

            if on_tool_use is not None:
                for block in tool_use_blocks:
                    await on_tool_use(block.name)

            tool_results = []
            for block in tool_use_blocks:
                result = await tool_executor(block.name, block.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result,
                })

            if on_tool_cycle is not None:
                serialized_tool_use = [
                    b.model_dump(mode="json") for b in tool_use_blocks
                ]
                await on_tool_cycle(serialized_tool_use, tool_results)

            msgs.append({"role": "assistant", "content": response.content})
            msgs.append({"role": "user", "content": tool_results})
