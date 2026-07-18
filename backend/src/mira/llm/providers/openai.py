"""OpenAI provider — the only module (besides ``anthropic.py``) allowed to
import the ``openai`` SDK.

Uses **Chat Completions** (``AsyncOpenAI().chat.completions.create``), not the
Responses API, for two reasons:

1. MIRA replays a full, stateless message list on every call (tool cycles are
   persisted and replayed — see the design overview, decision #2). That maps 1:1
   onto Chat Completions, which takes the whole ``messages`` array each request;
   the Responses API's server-side conversation state would be redundant.
2. Chat Completions is the de-facto compatibility surface implemented by vLLM,
   Ollama, LiteLLM proxies, and most in-house gateways. Combined with
   ``OPENAI_BASE_URL``, this single provider also covers an institution's
   OpenAI-compatible server.

Why NOT the Responses API (``/v1/responses``), despite OpenAI recommending it
for new projects (decision revisited 2026-07-18, kept Chat Completions):

- Its OpenAI-native strengths — an agentic-by-default loop, hosted tools
  (web_search/code_interpreter/MCP), and server-side stateful context
  (``store``/``previous_response_id``) — are things MIRA deliberately does not
  use: MIRA owns its tool-use loop (``LLMService``), executes code in its own
  Docker sandbox, and persists a provider-agnostic, Anthropic-shaped transcript
  it replays in full each turn (design decision #2). Adopting Responses' state
  model would bypass MIRA's daily caps / ``on_tool_cycle`` persistence and break
  provider-agnosticism.
- ``/v1/responses`` is not broadly implemented by the OpenAI-compatible in-house
  servers this provider targets (point 2); switching would drop that coverage.
- Reasoning + tools: the gpt-5.6 family *rejects* function tools on Chat
  Completions unless ``reasoning_effort`` is explicitly ``"none"`` (the model's
  default effort is non-none, and ``/v1/chat/completions`` errors 400 on the
  combination — pointing at ``/v1/responses`` instead). ``_build_params`` sends
  ``reasoning_effort="none"`` **only** when the request carries tools, so the
  tool-using personas work while tool-less calls (pipeline workers, tool-less
  turns) keep the model's default reasoning. Buying reasoning *and* tools would
  mean the Responses API, which this provider avoids for the reasons above.

Deployments that specifically want OpenAI-native features can ship a separate
Responses-based drop-in provider under ``MIRA_LLM_PROVIDER_DIR`` (session-2
plugin system) without touching this built-in.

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
- ``cache`` hint is ignored (OpenAI caches shared prefixes automatically); no
  ``cache_control`` is ever emitted, and any such key in replayed history is
  stripped.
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

# OpenAI finish_reason → MIRA stop_reason. Unknown values pass through: the
# service only special-cases "max_tokens" and detects tool use via response
# blocks, so an unmapped reason is harmless.
_FINISH_REASONS = {
    "stop": "end_turn",
    "tool_calls": "tool_use",
    "length": "max_tokens",
}


def _strip_cache_control(block: dict) -> dict:
    """Return a copy of ``block`` without a ``cache_control`` key (footgun 1)."""
    if "cache_control" not in block:
        return block
    return {k: v for k, v in block.items() if k != "cache_control"}


def _flatten_system(system: str | list[dict] | None) -> str | None:
    """Collapse a str/block-list system prompt into one string, or ``None``."""
    if system is None:
        return None
    if isinstance(system, str):
        return system
    parts: list[str] = []
    for block in system:
        if isinstance(block, dict):
            parts.append(block.get("text", ""))
        elif isinstance(block, str):
            parts.append(block)
    return "\n\n".join(parts)


def _content_to_text(content: object) -> str:
    """Reduce Anthropic-shaped ``tool_result`` content to a plain string."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
            elif isinstance(item, dict):
                parts.append(json.dumps(item))
        return "".join(parts)
    return json.dumps(content)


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


def _parse_arguments(raw: str | None, *, tool_name: str | None) -> dict:
    """Parse model-written tool-call arguments, wrapping failures (footgun 4)."""
    try:
        return json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        snippet = (raw or "")[:200]
        raise LLMProviderError(
            f"OpenAI tool call {tool_name!r} returned unparseable JSON "
            f"arguments: {snippet!r}",
            error_type="invalid_tool_arguments",
        ) from exc


def _map_usage(usage: object) -> LLMUsage:
    if usage is None:
        return LLMUsage(input_tokens=0, output_tokens=0)
    details = getattr(usage, "prompt_tokens_details", None)
    cached = getattr(details, "cached_tokens", 0) if details is not None else 0
    return LLMUsage(
        input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
        output_tokens=getattr(usage, "completion_tokens", 0) or 0,
        cache_read_input_tokens=cached or 0,
        # OpenAI does not bill cache writes separately.
        cache_creation_input_tokens=0,
    )


@register_provider
class OpenAIProvider(LLMProvider):
    """Chat Completions translation layer, ``base_url``-overridable."""

    name: ClassVar[str] = "openai"
    display_name: ClassVar[str] = "OpenAI"
    # Balanced mid-tier of the current generation (parallels the Anthropic
    # default's sonnet tier); override per deployment with MIRA_OPENAI_MODEL.
    default_model: ClassVar[str] = "gpt-5.6-terra"
    MODEL_TIERS: ClassVar[dict[str, str]] = {
        "fast": "gpt-5.6-luna",
        "balanced": "gpt-5.6-terra",
        "best": "gpt-5.6-sol",
    }

    def __init__(
        self, *, api_key: str, base_url: str | None = None, model: str | None = None
    ) -> None:
        kwargs: dict = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = AsyncOpenAI(**kwargs)
        # An exact-model pin (MIRA_OPENAI_MODEL) overrides every quality tier —
        # see ``LLMProvider.model_for_tier``.
        self._model_pin = model or None

    @classmethod
    def is_configured(cls) -> bool:
        return bool(os.environ.get("OPENAI_API_KEY"))

    @classmethod
    def create(cls) -> "LLMProvider":
        return cls(
            api_key=os.environ["OPENAI_API_KEY"],
            base_url=os.environ.get("OPENAI_BASE_URL"),
            model=os.environ.get("MIRA_OPENAI_MODEL"),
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
            # gpt-5.6+ rejects function tools on Chat Completions unless
            # reasoning_effort is explicitly 'none' (the model default is
            # non-none). Scope it to tool calls: tool-less calls keep the
            # model's default reasoning. See the module docstring.
            params["reasoning_effort"] = "none"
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
