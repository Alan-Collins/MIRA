"""OpenAI-compatible (local / self-hosted) provider — one of two modules
(besides ``anthropic.py``) allowed to import the ``openai`` SDK.

Uses **Chat Completions** (``AsyncOpenAI().chat.completions.create``), the
de-facto wire format implemented by vLLM, Ollama, LiteLLM proxies, and most
gateways. Its audience is a deployment's **own self-hosted model**: point it at
your server with ``LOCAL_LLM_BASE_URL`` and name the model with
``LOCAL_LLM_MODEL``. Chat Completions is the universal lowest-common-denominator
shape — every local stack that matters speaks it — so this single provider
reaches all of them. It also maps cleanly onto MIRA's stateless replay: MIRA
sends the whole ``messages`` array each call (tool cycles are persisted and
replayed — design decision #2), which is exactly Chat Completions' request shape.

For **real OpenAI** (the gpt-5.6 family), use the sibling ``openai_responses.py``
(``OpenAIResponsesProvider``, ``/v1/responses``) instead — it now carries the
plain "OpenAI" display name. The Responses API is the only way to get function
tools *and* reasoning together there: Chat Completions *rejects* function tools
unless ``reasoning_effort`` is ``"none"`` (the model default is non-none), yet
gpt-5.6-terra then *rejects tools with* ``reasoning_effort="none"`` — a dead end.
So this provider deliberately sends **no** ``reasoning_effort`` at all; local
servers don't need the hack, and real OpenAI gpt can't be served here regardless.

Translation is MIRA-internal (Anthropic-shaped) ⇄ OpenAI:

- ``system`` (str or block list) → one leading ``{"role": "system"}`` message
  (block lists are flattened by joining their ``text`` fields).
- Assistant ``tool_use`` blocks → ``tool_calls`` on the assistant message;
  user ``tool_result`` blocks → one ``{"role": "tool"}`` message *per* result
  (OpenAI requires one per ``tool_call_id``, immediately after the assistant
  message that made the calls — Anthropic packs them into one user message).
- ``output_config`` json_schema → ``response_format``. Shipped **non-strict**:
  strict mode requires ``additionalProperties: false`` + every property required
  at every level and forbids keywords like ``minLength``, which MIRA's summarizer
  schema uses. Per the session spec we do not edit persona schemas to chase it.
- ``cache`` hint is ignored (OpenAI-compatible servers cache shared prefixes
  automatically); no ``cache_control`` is ever emitted, and any such key in
  replayed history is stripped.
- ``max_tokens`` → ``max_completion_tokens`` (the current output-limit param;
  the ``gpt-5``-era models reject the legacy ``max_tokens``).
"""

from __future__ import annotations

import json
import os
from collections.abc import Awaitable, Callable
from typing import ClassVar

import openai
from openai import AsyncOpenAI

from ..base import LLMProvider, LLMProviderError, LLMRequest, LLMResponse, LLMUsage
from ..registry import register_provider
from ._openai_shared import (
    build_usage as _build_usage,
)
from ._openai_shared import (
    content_to_text as _content_to_text,
)
from ._openai_shared import (
    flatten_system as _flatten_system,
)
from ._openai_shared import (
    parse_arguments as _parse_arguments,
)
from ._openai_shared import (
    strip_cache_control as _strip_cache_control,
)

# OpenAI finish_reason → MIRA stop_reason. Unknown values pass through: the
# service only special-cases "max_tokens" and detects tool use via response
# blocks, so an unmapped reason is harmless.
_FINISH_REASONS = {
    "stop": "end_turn",
    "tool_calls": "tool_use",
    "length": "max_tokens",
}


def _translate_messages(messages: list[dict]) -> list[dict]:
    """Translate internal (Anthropic-shaped) messages to OpenAI messages.

    String content passes through. Assistant list content splits into text +
    ``tool_calls``. User list content emits one ``role:"tool"`` message per
    ``tool_result`` (in order, footgun 2), with any trailing user text following
    as its own user message.
    """
    out: list[dict] = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")
        if not isinstance(content, list):
            out.append({"role": role, "content": content})
            continue
        if role == "assistant":
            out.append(_translate_assistant_content(content))
        else:
            out.extend(_translate_user_content(content))
    return out


def _translate_assistant_content(content: list[dict]) -> dict:
    text_parts: list[str] = []
    tool_calls: list[dict] = []
    for raw in content:
        block = _strip_cache_control(raw)
        btype = block.get("type")
        if btype == "text":
            text_parts.append(block.get("text", ""))
        elif btype == "tool_use":
            tool_calls.append(
                {
                    "id": block.get("id"),
                    "type": "function",
                    "function": {
                        "name": block.get("name"),
                        "arguments": json.dumps(block.get("input", {})),
                    },
                }
            )
    text = "".join(text_parts)
    message: dict = {"role": "assistant"}
    if tool_calls:
        # OpenAI allows null content alongside tool_calls; keep any preamble text.
        message["content"] = text or None
        message["tool_calls"] = tool_calls
    else:
        message["content"] = text
    return message


def _translate_user_content(content: list[dict]) -> list[dict]:
    tool_messages: list[dict] = []
    text_parts: list[str] = []
    for raw in content:
        block = _strip_cache_control(raw)
        btype = block.get("type")
        if btype == "tool_result":
            tool_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": block.get("tool_use_id"),
                    "content": _content_to_text(block.get("content", "")),
                }
            )
        elif btype == "text":
            text_parts.append(block.get("text", ""))
    out = list(tool_messages)
    text = "".join(text_parts)
    if text:
        out.append({"role": "user", "content": text})
    return out


def _translate_tools(tools: list[dict] | None) -> list[dict] | None:
    if tools is None:
        return None
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool.get("description", ""),
                "parameters": tool.get("input_schema", {}),
            },
        }
        for tool in tools
    ]


def _translate_response_format(output_config: dict | None) -> dict | None:
    if output_config is None:
        return None
    fmt = output_config.get("format", {})
    if fmt.get("type") != "json_schema":
        return None
    # Non-strict (no "strict": true) — see the module docstring.
    return {
        "type": "json_schema",
        "json_schema": {"name": "response", "schema": fmt.get("schema", {})},
    }


def _map_usage(usage: object) -> LLMUsage:
    if usage is None:
        return LLMUsage(input_tokens=0, output_tokens=0)
    details = getattr(usage, "prompt_tokens_details", None)
    cached = getattr(details, "cached_tokens", 0) if details is not None else 0
    written = getattr(details, "cache_write_tokens", 0) if details is not None else 0
    return _build_usage(
        # prompt_tokens is inclusive of cached tokens; the helper subtracts them
        # so MIRA's input/cache_read fields stay disjoint.
        total_input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
        output_tokens=getattr(usage, "completion_tokens", 0) or 0,
        cached_tokens=cached or 0,
        cache_write_tokens=written or 0,
    )


@register_provider
class OpenAIProvider(LLMProvider):
    """Chat Completions translation layer for a self-hosted, OpenAI-compatible
    server. ``base_url`` is required (that's what makes it "local")."""

    name: ClassVar[str] = "openai"
    display_name: ClassVar[str] = "OpenAI-compatible (local / self-hosted)"
    # No hardcoded tier map: a local server typically serves one model, named
    # via LOCAL_LLM_MODEL. This placeholder is the last-resort fallback when the
    # deployment forgot to name its model — it will (correctly) be rejected by
    # the server, signalling the misconfiguration. Every tier falls back to it.
    default_model: ClassVar[str] = "local-model"

    def __init__(
        self, *, api_key: str, base_url: str | None = None, model: str | None = None
    ) -> None:
        kwargs: dict = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = AsyncOpenAI(**kwargs)
        # An exact-model pin (LOCAL_LLM_MODEL) overrides every quality tier —
        # see ``LLMProvider.model_for_tier``.
        self._model_pin = model or None

    @classmethod
    def is_configured(cls) -> bool:
        # A local server is defined by its URL; the key is usually ignored by
        # the server, so gate on the base URL. This also keeps the provider from
        # colliding with the Responses provider, which gates on OPENAI_API_KEY.
        return bool(os.environ.get("LOCAL_LLM_BASE_URL"))

    @classmethod
    def create(cls) -> "LLMProvider":
        return cls(
            # Local servers usually ignore the key but the SDK requires a
            # non-empty string; default to a placeholder.
            api_key=os.environ.get("LOCAL_LLM_API_KEY") or "local",
            base_url=os.environ["LOCAL_LLM_BASE_URL"],
            model=os.environ.get("LOCAL_LLM_MODEL"),
        )

    async def generate(
        self,
        request: LLMRequest,
        *,
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMResponse:
        params = self._build_params(request)
        try:
            if on_delta is None:
                completion = await self._client.chat.completions.create(**params)
                return self._to_response(completion)
            return await self._stream(params, on_delta)
        except openai.APIError as exc:
            raise self._wrap_error(exc) from exc

    def _build_params(self, request: LLMRequest) -> dict:
        messages = _translate_messages(request.messages)
        system = _flatten_system(request.system)
        if system is not None:
            messages = [{"role": "system", "content": system}, *messages]
        params: dict = {
            "model": request.model,
            "max_completion_tokens": request.max_tokens,
            "messages": messages,
        }
        tools = _translate_tools(request.tools)
        if tools is not None:
            params["tools"] = tools
        response_format = _translate_response_format(request.output_config)
        if response_format is not None:
            params["response_format"] = response_format
        return params

    def _to_response(self, completion: object) -> LLMResponse:
        choice = completion.choices[0]  # type: ignore[attr-defined]
        message = choice.message
        content: list[dict] = []
        text = getattr(message, "content", None)
        if text:
            content.append({"type": "text", "text": text})
        for call in getattr(message, "tool_calls", None) or []:
            content.append(
                {
                    "type": "tool_use",
                    "id": call.id,
                    "name": call.function.name,
                    "input": _parse_arguments(
                        call.function.arguments, tool_name=call.function.name
                    ),
                }
            )
        return LLMResponse(
            content=content,
            stop_reason=self._map_finish_reason(choice.finish_reason),
            usage=_map_usage(getattr(completion, "usage", None)),
            model=getattr(completion, "model", None),  # type: ignore[arg-type]
        )

    async def _stream(
        self,
        params: dict,
        on_delta: Callable[[str], Awaitable[None]],
    ) -> LLMResponse:
        """Stream one turn, forwarding text deltas until a tool call begins.

        Once the first ``delta.tool_calls`` chunk arrives, text forwarding stops
        (the preamble already forwarded is left intact for the service to
        finalize). ``include_usage`` is requested so the trailing usage chunk
        arrives — without it, daily-cap accounting silently breaks (footgun 5).
        """
        stream_params = {
            **params,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        stream = await self._client.chat.completions.create(**stream_params)

        text_parts: list[str] = []
        # index -> {"id", "name", "args": [fragments]}
        tool_fragments: dict[int, dict] = {}
        finish_reason: str | None = None
        usage: object = None
        model: str | None = None
        tool_seen = False

        async for chunk in stream:
            if getattr(chunk, "usage", None) is not None:
                usage = chunk.usage
            if getattr(chunk, "model", None):
                model = chunk.model
            choices = getattr(chunk, "choices", None) or []
            if not choices:
                continue
            choice = choices[0]
            if getattr(choice, "finish_reason", None) is not None:
                finish_reason = choice.finish_reason
            delta = getattr(choice, "delta", None)
            if delta is None:
                continue
            if getattr(delta, "tool_calls", None):
                tool_seen = True
                for tc in delta.tool_calls:
                    frag = tool_fragments.setdefault(
                        tc.index, {"id": None, "name": None, "args": []}
                    )
                    if getattr(tc, "id", None):
                        frag["id"] = tc.id
                    func = getattr(tc, "function", None)
                    if func is not None:
                        if getattr(func, "name", None):
                            frag["name"] = func.name
                        if getattr(func, "arguments", None):
                            frag["args"].append(func.arguments)
            text = getattr(delta, "content", None)
            if text:
                text_parts.append(text)
                if not tool_seen:
                    await on_delta(text)

        content: list[dict] = []
        joined = "".join(text_parts)
        if joined:
            content.append({"type": "text", "text": joined})
        for index in sorted(tool_fragments):
            frag = tool_fragments[index]
            content.append(
                {
                    "type": "tool_use",
                    "id": frag["id"],
                    "name": frag["name"],
                    "input": _parse_arguments("".join(frag["args"]), tool_name=frag["name"]),
                }
            )
        return LLMResponse(
            content=content,
            stop_reason=self._map_finish_reason(finish_reason),
            usage=_map_usage(usage),
            model=model,  # type: ignore[arg-type]
        )

    @staticmethod
    def _map_finish_reason(reason: str | None) -> str:
        if reason is None:
            return None  # type: ignore[return-value]
        return _FINISH_REASONS.get(reason, reason)

    def _wrap_error(self, exc: openai.APIError) -> LLMProviderError:
        return LLMProviderError(
            str(getattr(exc, "message", None) or exc),
            status_code=getattr(exc, "status_code", None),
            error_type=getattr(exc, "type", None),
            request_id=getattr(exc, "request_id", None),
        )
