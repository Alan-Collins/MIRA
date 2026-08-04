"""Anthropic provider — the only module allowed to import the ``anthropic`` SDK.

MIRA's internal wire format *is* the Anthropic message/content-block/tool shape,
so this provider is nearly a pass-through: it applies explicit prompt-cache
breakpoints when asked, makes one ``messages.create``/``messages.stream`` call,
and converts the SDK response into plain dicts.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from typing import ClassVar

from anthropic import APIError, AsyncAnthropic

from ..base import LLMProvider, LLMProviderError, LLMRequest, LLMResponse, LLMUsage
from ..registry import register_provider

_EPHEMERAL = {"type": "ephemeral"}

# Content-block keys the Anthropic *input* schema accepts, per block type. SDK
# response models use ``extra="allow"``, so a returned block can carry
# output-only fields (e.g. structured-output ``parsed_output``) that the API
# rejects — "Extra inputs are not permitted" — when the same block is replayed as
# input on the next tool-loop iteration or on a later turn. We persist and replay
# exactly what ``_to_response`` produces, so strip response blocks down to
# input-valid keys here, at the source. Block types MIRA does not generate are
# passed through untouched (their required fields, e.g. a thinking signature,
# must survive).
_INPUT_BLOCK_KEYS: dict[str, frozenset[str]] = {
    "text": frozenset({"type", "text", "citations", "cache_control"}),
    "tool_use": frozenset({"type", "id", "name", "input", "cache_control"}),
}


def _sanitize_block(block: dict) -> dict:
    """Drop output-only fields from a response content block (see ``_INPUT_BLOCK_KEYS``)."""
    allowed = _INPUT_BLOCK_KEYS.get(block.get("type"))
    if allowed is None:
        return block
    return {k: v for k, v in block.items() if k in allowed}


def _sanitize_outbound_messages(messages: list[dict]) -> list[dict]:
    """Strip output-only fields from replayed message content blocks.

    ``_to_response`` now cleans blocks at the source, but conversations whose tool
    cycles were persisted *before* that fix still carry e.g. ``parsed_output`` in
    the stored history. Cleaning outbound too lets those sessions recover instead
    of 400ing forever. Block types outside ``_INPUT_BLOCK_KEYS`` (``tool_result``,
    images, thinking, …) pass through ``_sanitize_block`` untouched, so this only
    ever removes fields the input schema would reject.
    """
    out: list[dict] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list) and any(isinstance(b, dict) for b in content):
            msg = {
                **msg,
                "content": [
                    _sanitize_block(b) if isinstance(b, dict) else b for b in content
                ],
            }
        out.append(msg)
    return out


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
    Skips messages whose content is neither a string nor a list of dict blocks;
    the system breakpoint still covers the bulk in that case.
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


def _error_body_field(exc: APIError, key: str) -> object | None:
    body = getattr(exc, "body", None)
    if not isinstance(body, dict):
        return None
    error = body.get("error")
    if not isinstance(error, dict):
        return None
    return error.get(key)


@register_provider
class AnthropicProvider(LLMProvider):
    """Thin translation layer over ``AsyncAnthropic.messages``."""

    name: ClassVar[str] = "anthropic"
    display_name: ClassVar[str] = "Anthropic (Claude)"
    default_model: ClassVar[str] = "claude-sonnet-4-6"
    MODEL_TIERS: ClassVar[dict[str, str]] = {
        "fast": "claude-haiku-4-5",
        "balanced": "claude-sonnet-4-6",
        "best": "claude-opus-4-8",
    }

    def __init__(self, *, api_key: str, model: str | None = None) -> None:
        self._client = AsyncAnthropic(api_key=api_key)
        # An exact-model pin (MIRA_ANTHROPIC_MODEL) overrides every quality tier
        # while this provider is the active one — see ``LLMProvider.model_for_tier``.
        self._model_pin = model or None

    @classmethod
    def is_configured(cls) -> bool:
        return bool(os.environ.get("ANTHROPIC_API_KEY"))

    @classmethod
    def create(cls) -> "LLMProvider":
        return cls(
            api_key=os.environ["ANTHROPIC_API_KEY"],
            model=os.environ.get("MIRA_ANTHROPIC_MODEL"),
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
                sdk_response = await self._client.messages.create(**params)
            else:
                sdk_response = await self._stream_message(
                    params=params, on_delta=on_delta
                )
        except APIError as exc:
            raise self._wrap_error(exc) from exc
        return self._to_response(sdk_response)

    def _build_params(self, request: LLMRequest) -> dict:
        """Assemble SDK kwargs, applying cache breakpoints when hinted.

        Prompt caching places an explicit breakpoint on the system prefix and on
        the second-to-last message — never a top-level auto-breakpoint, which
        would anchor on the volatile final turn (see ``_system_with_cache`` /
        ``_messages_with_cache``). ``system`` is omitted when ``None`` because the
        API rejects an explicit null.
        """
        system_param = (
            _system_with_cache(request.system) if request.cache else request.system
        )
        outbound = _sanitize_outbound_messages(request.messages)
        messages_param = (
            _messages_with_cache(outbound) if request.cache else outbound
        )
        params: dict = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "messages": messages_param,
        }
        if system_param is not None:
            params["system"] = system_param
        if request.tools is not None:
            params["tools"] = request.tools
        if request.output_config is not None:
            params["output_config"] = request.output_config
        return params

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
        left intact for the caller to finalize via ``on_preamble``. The
        ``tool_seen`` flag is per-call, so each iteration of the service's tool
        loop starts fresh.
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

    def _to_response(self, sdk_response: object) -> LLMResponse:
        content = [
            _sanitize_block(block.model_dump(mode="json"))  # type: ignore[attr-defined]
            for block in sdk_response.content  # type: ignore[attr-defined]
        ]
        usage = sdk_response.usage  # type: ignore[attr-defined]
        return LLMResponse(
            content=content,
            stop_reason=getattr(sdk_response, "stop_reason", None),  # type: ignore[arg-type]
            usage=LLMUsage(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_input_tokens=getattr(usage, "cache_read_input_tokens", 0)
                or 0,
                cache_creation_input_tokens=getattr(
                    usage, "cache_creation_input_tokens", 0
                )
                or 0,
            ),
            model=getattr(sdk_response, "model", None),  # type: ignore[arg-type]
        )

    def _wrap_error(self, exc: APIError) -> LLMProviderError:
        body = getattr(exc, "body", None)
        request_id = None
        if isinstance(body, dict):
            request_id = body.get("request_id")
        if request_id is None:
            request_id = getattr(exc, "request_id", None)
        status = getattr(exc, "status_code", None)
        error_type = _error_body_field(exc, "type") or getattr(exc, "type", None)
        error_message = _error_body_field(exc, "message") or str(exc)
        return LLMProviderError(
            str(error_message),
            status_code=status,
            error_type=error_type,  # type: ignore[arg-type]
            request_id=request_id,
        )
