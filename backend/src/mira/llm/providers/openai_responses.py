"""OpenAI **Responses** provider (``/v1/responses``).

A sibling of ``openai.py`` (Chat Completions), not a replacement. Chat
Completions stays the target for OpenAI-compatible in-house servers (vLLM,
Ollama, gateways) that rarely implement ``/v1/responses``; this provider targets
real OpenAI, where the Responses API is the recommended surface and — crucially
for MIRA — lets a reasoning model call **function tools and reason at the same
time**. On Chat Completions the gpt-5.6 family rejects function tools unless
``reasoning_effort`` is forced to ``"none"``, so every tool-using MIRA persona
loses reasoning; Responses removes that tradeoff.

MIRA's design principles shape what we send. MIRA owns its tool-use loop, runs
code in its own Docker sandbox, and replays a provider-agnostic, Anthropic-shaped
transcript in full on every turn, so the Responses API's agentic extras are all
deliberately left **off**:

- **Hosted tools** (``web_search``, ``file_search``, ``code_interpreter``,
  ``computer_use``, ``image_generation``, remote MCP) are never added to
  ``tools`` — only MIRA's own function tools are sent, so none of them can fire.
- **``store: False``** — no server-side retention; MIRA replays its own state and
  must not have OpenAI persist conversation data.
- **``previous_response_id`` / Conversations API** — unused; every call replays
  the full transcript statelessly, exactly as the Anthropic and CC providers do.
- **Reasoning items are discarded**, not preserved across the tool loop (we do
  not request ``reasoning.encrypted_content``). Reasoning still helps *within* a
  turn; MIRA's Anthropic-shaped wire format only carries ``text`` and
  ``tool_use``, so nothing model-private crosses turns — provider-agnosticism
  intact. ``reasoning.summary`` is likewise not requested (students never see
  chain-of-thought).

Translation (MIRA-internal, Anthropic-shaped ⇄ Responses):

- ``system`` (str or block list) → top-level ``instructions`` (flattened). Resent
  every call since we are stateless.
- messages → typed ``input`` items: assistant ``tool_use`` → a ``function_call``
  item (linked by ``call_id``); user ``tool_result`` → a ``function_call_output``
  item; plain text → ``role``/``content`` message items.
- The Responses ``call_id`` (not the ``fc_...`` item id) is surfaced as the
  internal ``tool_use.id`` so replayed ``function_call_output`` items link back.
- ``tools`` ``input_schema`` → the flat, internally-tagged function shape,
  shipped ``strict: False`` (MIRA's schemas use keywords strict mode forbids —
  same rationale as the CC provider's non-strict ``response_format``).
- ``output_config`` json_schema → ``text.format`` (non-strict).
- ``max_tokens`` → ``max_output_tokens``.
- ``reasoning_effort`` (deployment-wide, from ``LLMService``) → ``reasoning.effort``;
  ``None`` omits it (model default).
- ``cache`` places one **explicit** ``prompt_cache_breakpoint`` on the last
  stable user item (``_with_cache_breakpoint``). Implicit caching alone is not
  enough here: it breakpoints the latest message, which carries volatile
  per-turn context, so nothing it writes is ever matchable again. MIRA's own
  ``cache_control`` markers in replayed history are still stripped — they are
  Anthropic's wire form, and placement is decided here.

Batch may need a deployment of its own. On real OpenAI it does not: the same
key, endpoint and model serve both, and the batch env below stays unset. Azure
OpenAI / AI Foundry splits them — a real-time deployment SKU
(``Standard``/``GlobalStandard``/``DataZoneStandard``) is refused by the batch
API, which requires a second deployment of the *same model* under a ``*Batch``
SKU (``GlobalBatch``/``DataZoneBatch``) with its own arbitrary name. So:

- ``MIRA_OPENAI_BATCH_MODEL`` — deployment/model id for batched calls. Usually
  the only one needed, since the batch deployment normally lives in the same
  resource. It *overwrites* the model on every batch line rather than filling a
  gap, because callers resolve the live model into their kwargs before
  submitting.
- ``OPENAI_BATCH_BASE_URL`` / ``OPENAI_BATCH_API_KEY`` — only when the batch
  deployment sits in a different resource. Either one builds a second client
  used for submission, polling and result downloads alike (a batch belongs to
  the resource it was submitted to); the other falls back to the live value.
"""

from __future__ import annotations

import json
import os
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import ClassVar

import openai
from openai import AsyncOpenAI

from ..base import (
    BatchPoll,
    BatchRequestItem,
    BatchResult,
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    LLMUsage,
)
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


# OpenAI's Batch API addresses the same endpoint the live path posts to, and
# offers a single completion window.
_BATCH_ENDPOINT = "/v1/responses"
_BATCH_WINDOW = "24h"


_CACHE_BREAKPOINT = {"mode": "explicit"}


def _cache_breakpoints_enabled() -> bool:
    """Whether to emit explicit prompt-cache breakpoints (default: yes).

    Models *before* the gpt-5.6 family reject ``prompt_cache_breakpoint`` with a
    400, so a deployment pinned to an older model sets
    ``MIRA_OPENAI_CACHE_BREAKPOINTS=0``. The default is on because this provider
    targets gpt-5.6 and later (it owns their tier map), where leaving the cache
    to implicit mode costs real money — see ``_with_cache_breakpoint``.
    """
    return os.getenv("MIRA_OPENAI_CACHE_BREAKPOINTS", "1").strip().lower() not in {
        "0", "false", "no", "off",
    }


def _with_cache_breakpoint(items: list[dict]) -> list[dict]:
    """Mark the last *stable* user message item with an explicit cache breakpoint.

    gpt-5.6 and later cache at breakpoints rather than by longest common prefix.
    The default ``implicit`` mode places one on the **latest** message — a
    position MIRA can never reproduce, because the final user turn carries the
    per-request ``<session_context>`` block (learning brief, active assignment)
    that ``orchestration/prompt_context.with_session_context`` rebuilds every
    turn. Every entry implicit mode writes is therefore unmatchable on the next
    turn, and only the instructions+tools head is ever re-read: measured against
    a live 50-call mentor session, ``cached_tokens`` sat at a constant 7,385
    while the prompt grew to 18,099.

    Marking a *stable* item fixes it: everything up to that point is replayed
    byte-identically next turn, so the entry matches and the transcript caches
    incrementally. Same rule, and the same reasoning, as
    ``anthropic._messages_with_cache`` anchoring on ``messages[-2]``.

    The anchor is the **second-to-last** user message item, not the last. The
    volatile turn is always the last user *message* item — ``with_session_context``
    targets the final user message, and mid-tool-loop the only items appended
    after it are ``function_call`` / ``function_call_output``, which carry no
    content blocks and cannot hold a breakpoint anyway. Anchoring one user turn
    back is therefore stable in both shapes, at the cost of leaving one exchange
    out of the cached prefix. Returns ``items`` unchanged when fewer than two
    user message items exist.
    """
    marks = [
        i
        for i, item in enumerate(items)
        if item.get("role") == "user" and isinstance(item.get("content"), str)
    ]
    if len(marks) < 2:
        return items
    target = marks[-2]
    item = items[target]
    out = list(items)
    out[target] = {
        **item,
        "content": [
            {
                "type": "input_text",
                "text": item["content"],
                "prompt_cache_breakpoint": _CACHE_BREAKPOINT,
            }
        ],
    }
    return out


def _input_items(request: LLMRequest) -> list[dict]:
    """The ``input`` array, with a cache breakpoint when the caller asked to cache.

    ``cache=False`` (the pipeline workers) gets none: those calls share no prefix
    with each other, so a breakpoint would only incur cache-write charges, which
    gpt-5.6 bills.
    """
    items = _translate_input(request.messages)
    if request.cache and _cache_breakpoints_enabled():
        return _with_cache_breakpoint(items)
    return items


def _translate_input(messages: list[dict]) -> list[dict]:
    """Translate internal (Anthropic-shaped) messages to Responses input items.

    String content passes through as a message item. Assistant list content
    becomes an optional preamble message plus one ``function_call`` item per
    ``tool_use``. User list content becomes one ``function_call_output`` item per
    ``tool_result`` (in order), with any trailing user text as its own message.
    """
    out: list[dict] = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")
        if not isinstance(content, list):
            out.append({"role": role, "content": content})
            continue
        if role == "assistant":
            out.extend(_translate_assistant_content(content))
        else:
            out.extend(_translate_user_content(content))
    return out


def _translate_assistant_content(content: list[dict]) -> list[dict]:
    text_parts: list[str] = []
    calls: list[dict] = []
    for raw in content:
        block = _strip_cache_control(raw)
        btype = block.get("type")
        if btype == "text":
            text_parts.append(block.get("text", ""))
        elif btype == "tool_use":
            calls.append(
                {
                    "type": "function_call",
                    "call_id": block.get("id"),
                    "name": block.get("name"),
                    "arguments": json.dumps(block.get("input", {})),
                }
            )
    items: list[dict] = []
    text = "".join(text_parts)
    if text:
        items.append({"role": "assistant", "content": text})
    items.extend(calls)
    return items


def _translate_user_content(content: list[dict]) -> list[dict]:
    outputs: list[dict] = []
    text_parts: list[str] = []
    for raw in content:
        block = _strip_cache_control(raw)
        btype = block.get("type")
        if btype == "tool_result":
            outputs.append(
                {
                    "type": "function_call_output",
                    "call_id": block.get("tool_use_id"),
                    "output": _content_to_text(block.get("content", "")),
                }
            )
        elif btype == "text":
            text_parts.append(block.get("text", ""))
    items = list(outputs)
    text = "".join(text_parts)
    if text:
        items.append({"role": "user", "content": text})
    return items


def _translate_tools(tools: list[dict] | None) -> list[dict] | None:
    if tools is None:
        return None
    # Responses function tools are internally tagged (flat), unlike Chat
    # Completions' nested ``function`` object. Non-strict on purpose.
    return [
        {
            "type": "function",
            "name": tool["name"],
            "description": tool.get("description", ""),
            "parameters": tool.get("input_schema", {}),
            "strict": False,
        }
        for tool in tools
    ]


def _translate_text_format(output_config: dict | None) -> dict | None:
    if output_config is None:
        return None
    fmt = output_config.get("format", {})
    if fmt.get("type") != "json_schema":
        return None
    # Non-strict (see module docstring / CC provider rationale).
    return {
        "type": "json_schema",
        "name": "response",
        "schema": fmt.get("schema", {}),
        "strict": False,
    }


def _map_usage(usage: object) -> LLMUsage:
    if usage is None:
        return LLMUsage(input_tokens=0, output_tokens=0)
    in_details = getattr(usage, "input_tokens_details", None)
    cached = getattr(in_details, "cached_tokens", 0) if in_details is not None else 0
    written = (
        getattr(in_details, "cache_write_tokens", 0) if in_details is not None else 0
    )
    out_details = getattr(usage, "output_tokens_details", None)
    reasoning = (
        getattr(out_details, "reasoning_tokens", 0) if out_details is not None else 0
    )
    return _build_usage(
        # Responses reports an input total inclusive of cached tokens; the
        # helper subtracts them so MIRA's fields stay disjoint.
        total_input_tokens=getattr(usage, "input_tokens", 0) or 0,
        # output_tokens already includes any reasoning tokens (billed as output).
        output_tokens=getattr(usage, "output_tokens", 0) or 0,
        cached_tokens=cached or 0,
        # Billable on gpt-5.6+ Standard deployments; absent elsewhere.
        cache_write_tokens=written or 0,
        reasoning_tokens=reasoning or 0,
    )


def _as_namespace(value: object) -> object:
    """Recursively wrap parsed JSON so the SDK-shaped readers work on it.

    Batch results arrive as plain JSON, not SDK models, but everything the
    provider reads uses attribute access. Wrapping rather than writing a second,
    dict-based parser is what keeps batch and live responses from drifting.
    """
    if isinstance(value, dict):
        return SimpleNamespace(**{k: _as_namespace(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_as_namespace(item) for item in value]
    return value


def _parse_batch_lines(text: str) -> list[BatchResult]:
    """Parse one batch result file (output or error) into ``BatchResult``s."""
    results: list[BatchResult] = []
    for line in text.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        record = json.loads(line)
        custom_id = record.get("custom_id") or ""
        # Error-file shape: a top-level ``error``, no response envelope.
        if record.get("error"):
            results.append(
                BatchResult(custom_id=custom_id, error=_error_text(record["error"]))
            )
            continue
        envelope = record.get("response") or {}
        body = envelope.get("body") or {}
        if envelope.get("status_code") != 200 or body.get("error"):
            results.append(
                BatchResult(
                    custom_id=custom_id,
                    error=_error_text(body.get("error"))
                    or f"batch item failed with status {envelope.get('status_code')}",
                )
            )
            continue
        results.append(
            BatchResult(
                custom_id=custom_id,
                response=OpenAIResponsesProvider._to_response(_as_namespace(body)),
            )
        )
    return results


# Each terminal batch status reports its end time under its own field.
_TERMINAL_TIME_FIELD = {
    "completed": "completed_at",
    "failed": "failed_at",
    "expired": "expired_at",
    "cancelled": "cancelled_at",
}


def _batch_timestamps(batch: object, status: str) -> tuple[int | None, int | None]:
    """OpenAI's own (created_at, end_at) for a batch, in epoch seconds.

    ``created_at`` is when OpenAI accepted the batch, so it pairs with the
    status-specific end field to give true provider-side turnaround, free of the
    poll-interval lag in our local stamps.
    """
    started = getattr(batch, "created_at", None)
    ended = None
    field = _TERMINAL_TIME_FIELD.get(status)
    if field is not None:
        ended = getattr(batch, field, None)
    return (
        int(started) if started is not None else None,
        int(ended) if ended is not None else None,
    )


def _error_text(error: object) -> str:
    if isinstance(error, dict):
        return str(error.get("message") or error)
    return str(error) if error else ""


@register_provider
class OpenAIResponsesProvider(LLMProvider):
    """OpenAI Responses translation layer, ``base_url``-overridable."""

    name: ClassVar[str] = "openai_responses"
    # This is the provider that actually works against real OpenAI (tools +
    # reasoning together), so it owns the plain "OpenAI" name. The Chat
    # Completions provider is scoped to local / OpenAI-compatible servers.
    display_name: ClassVar[str] = "OpenAI"
    # Real-OpenAI gpt-5.6 tier map. (The sibling Chat Completions provider is
    # local-only and defines no tiers, so this can no longer be shared with it.)
    default_model: ClassVar[str] = "gpt-5.6-terra"
    MODEL_TIERS: ClassVar[dict[str, str]] = {
        "fast": "gpt-5.6-luna",
        "balanced": "gpt-5.6-terra",
        "best": "gpt-5.6-sol",
    }
    # The one built-in provider that honours the deployment-wide effort setting
    # (mapped to ``reasoning.effort`` below).
    SUPPORTS_REASONING_EFFORT: ClassVar[bool] = True
    # Batch is implemented below; MIRA routes background pipelines through it.
    SUPPORTS_BATCH: ClassVar[bool] = True

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str | None = None,
        model: str | None = None,
        batch_model: str | None = None,
        batch_base_url: str | None = None,
        batch_api_key: str | None = None,
    ) -> None:
        kwargs: dict = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = AsyncOpenAI(**kwargs)
        self._model_pin = model or None
        # Batch may need its own deployment, and possibly its own resource: on
        # Azure a real-time deployment SKU (``DataZoneStandard``) is refused by
        # the batch API, which needs a ``*Batch`` SKU — a *second* deployment of
        # the same model, addressed by its own name. Unset everywhere ⇒ batch is
        # indistinguishable from the live path, as it is on real OpenAI.
        self._batch_model_pin = batch_model or None
        self._batch_client_override: AsyncOpenAI | None = None
        if batch_base_url or batch_api_key:
            batch_kwargs: dict = {"api_key": batch_api_key or api_key}
            # A key-only override means the same endpoint with different
            # credentials; falling back to the SDK default would silently point
            # batch at api.openai.com.
            if batch_base_url or base_url:
                batch_kwargs["base_url"] = batch_base_url or base_url
            self._batch_client_override = AsyncOpenAI(**batch_kwargs)

    @property
    def _batch_client(self) -> AsyncOpenAI:
        """Client for every batch call: files, batches, and result downloads.

        A batch is owned by the resource it was submitted to, so submission and
        polling must not drift apart. Defaults to the live client.
        """
        return self._batch_client_override or self._client

    @classmethod
    def is_configured(cls) -> bool:
        return bool(os.environ.get("OPENAI_API_KEY"))

    @classmethod
    def create(cls) -> "LLMProvider":
        return cls(
            api_key=os.environ["OPENAI_API_KEY"],
            base_url=os.environ.get("OPENAI_BASE_URL"),
            model=os.environ.get("MIRA_OPENAI_MODEL"),
            batch_model=os.environ.get("MIRA_OPENAI_BATCH_MODEL"),
            batch_base_url=os.environ.get("OPENAI_BATCH_BASE_URL"),
            batch_api_key=os.environ.get("OPENAI_BATCH_API_KEY"),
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
                response = await self._client.responses.create(**params)
                return self._to_response(response)
            return await self._stream(params, on_delta)
        except openai.APIError as exc:
            raise self._wrap_error(exc) from exc

    def _build_params(self, request: LLMRequest) -> dict:
        params: dict = {
            "model": request.model,
            "max_output_tokens": request.max_tokens,
            "input": _input_items(request),
            # MIRA replays its own transcript and must not have OpenAI retain
            # conversation state; keeps the flow stateless / ZDR-friendly.
            "store": False,
            # A long session eventually outgrows the context window. Dropping
            # middle context degrades the reply; a 400 ends the session, so
            # prefer the former.
            "truncation": "auto",
        }
        if request.conv_id:
            # Steers same-prefix requests onto the same cache. Purely a routing
            # hint — it never changes what the model sees.
            params["prompt_cache_key"] = request.conv_id
        if request.user_id is not None:
            # Derived handle, not the username: enough for OpenAI to attribute
            # abuse to one account without shipping student identities.
            params["safety_identifier"] = f"mira-user-{request.user_id}"
        instructions = _flatten_system(request.system)
        if instructions is not None:
            params["instructions"] = instructions
        tools = _translate_tools(request.tools)
        if tools is not None:
            params["tools"] = tools
        text_format = _translate_text_format(request.output_config)
        if text_format is not None:
            params["text"] = {"format": text_format}
        if request.reasoning_effort:
            params["reasoning"] = {"effort": request.reasoning_effort}
        return params

    @staticmethod
    def _to_response(response: object) -> LLMResponse:
        text_parts: list[str] = []
        tool_uses: list[dict] = []
        for item in getattr(response, "output", None) or []:
            itype = getattr(item, "type", None)
            if itype == "message":
                for part in getattr(item, "content", None) or []:
                    if getattr(part, "type", None) == "output_text":
                        text_parts.append(getattr(part, "text", "") or "")
            elif itype == "function_call":
                tool_uses.append(
                    {
                        "type": "tool_use",
                        # call_id (not the fc_... item id) links to the output.
                        "id": item.call_id,
                        "name": item.name,
                        "input": _parse_arguments(item.arguments, tool_name=item.name),
                    }
                )
            # reasoning (and any other) item types are intentionally discarded.
        content: list[dict] = []
        joined = "".join(text_parts)
        if joined:
            content.append({"type": "text", "text": joined})
        content.extend(tool_uses)
        return LLMResponse(
            content=content,
            stop_reason=OpenAIResponsesProvider._stop_reason(response, bool(tool_uses)),
            usage=_map_usage(getattr(response, "usage", None)),
            model=getattr(response, "model", None),  # type: ignore[arg-type]
        )

    async def _stream(
        self,
        params: dict,
        on_delta: Callable[[str], Awaitable[None]],
    ) -> LLMResponse:
        """Stream one turn over typed Responses events.

        Text deltas are forwarded through ``on_delta`` until a tool call begins
        (``response.output_item.added`` for a ``function_call``), after which
        forwarding stops — any preamble already forwarded is finalized by the
        service. The full content and usage are read from the terminal
        ``response.completed`` / ``response.incomplete`` event's ``response``.
        """
        stream = await self._client.responses.create(**params, stream=True)
        final_response: object = None
        tool_seen = False

        async for event in stream:
            etype = getattr(event, "type", None)
            if etype == "response.output_text.delta":
                if not tool_seen:
                    delta = getattr(event, "delta", "") or ""
                    if delta:
                        await on_delta(delta)
            elif etype == "response.output_item.added":
                item = getattr(event, "item", None)
                if getattr(item, "type", None) == "function_call":
                    tool_seen = True
            elif etype == "response.function_call_arguments.delta":
                tool_seen = True
            elif etype in ("response.completed", "response.incomplete"):
                final_response = getattr(event, "response", None)
            elif etype == "response.failed":
                resp = getattr(event, "response", None)
                err = getattr(resp, "error", None)
                raise LLMProviderError(
                    str(getattr(err, "message", None) or "Responses stream failed"),
                    error_type=getattr(err, "code", None),
                )

        if final_response is None:
            raise LLMProviderError(
                "Responses stream ended without a terminal response event"
            )
        return self._to_response(final_response)

    # ---- Batch ------------------------------------------------------------

    async def submit_batch(self, items: list[BatchRequestItem]) -> str:
        """Upload the items as a JSONL file and open a 24h batch over it.

        Each line reuses ``_build_params`` verbatim, so a batched turn is byte-
        identical to the live call it replaces — batching must change *when* a
        result arrives, never what it says.
        """
        if not items:
            raise ValueError("cannot submit an empty batch")
        seen: set[str] = set()
        lines: list[str] = []
        for item in items:
            if item.custom_id in seen:
                raise ValueError(f"duplicate custom_id in batch: {item.custom_id!r}")
            seen.add(item.custom_id)
            body = self._build_params(item.request)
            if self._batch_model_pin:
                # Overwrite rather than fill a gap: callers bake the *live*
                # model into their kwargs (the summarizer resolves it up front),
                # so a pin that only applied when the field was empty would
                # still address the wrong deployment.
                body["model"] = self._batch_model_pin
            lines.append(
                json.dumps(
                    {
                        "custom_id": item.custom_id,
                        "method": "POST",
                        "url": _BATCH_ENDPOINT,
                        "body": body,
                    }
                )
            )
        payload = ("\n".join(lines) + "\n").encode()
        try:
            uploaded = await self._batch_client.files.create(
                file=("mira-batch.jsonl", payload), purpose="batch"
            )
            batch = await self._batch_client.batches.create(
                input_file_id=uploaded.id,
                endpoint=_BATCH_ENDPOINT,
                completion_window=_BATCH_WINDOW,
            )
        except openai.APIError as exc:
            raise self._wrap_error(exc) from exc
        return batch.id

    async def poll_batch(self, batch_id: str) -> BatchPoll:
        """Report the batch's state, parsing both result files once terminal."""
        try:
            batch = await self._batch_client.batches.retrieve(batch_id)
            status = getattr(batch, "status", None) or "in_progress"
            started, ended = _batch_timestamps(batch, status)
            poll = BatchPoll(
                status=status,
                results=[],
                provider_submitted_at=started,
                provider_completed_at=ended,
            )
            if not poll.is_terminal:
                return poll
            results: list[BatchResult] = []
            # Successful and rejected items are split across two files; an item
            # appears in exactly one, so both have to be read or a job hangs
            # waiting for a result that will never arrive.
            for file_id in (
                getattr(batch, "output_file_id", None),
                getattr(batch, "error_file_id", None),
            ):
                if file_id:
                    content = await self._batch_client.files.content(file_id)
                    results.extend(_parse_batch_lines(getattr(content, "text", "") or ""))
        except openai.APIError as exc:
            raise self._wrap_error(exc) from exc
        return BatchPoll(
            status=status,
            results=results,
            provider_submitted_at=started,
            provider_completed_at=ended,
        )

    @staticmethod
    def _stop_reason(response: object, has_tool_use: bool) -> str:
        if getattr(response, "status", None) == "incomplete":
            details = getattr(response, "incomplete_details", None)
            if getattr(details, "reason", None) == "max_output_tokens":
                return "max_tokens"
        if has_tool_use:
            return "tool_use"
        return "end_turn"

    def _wrap_error(self, exc: openai.APIError) -> LLMProviderError:
        return LLMProviderError(
            str(getattr(exc, "message", None) or exc),
            status_code=getattr(exc, "status_code", None),
            error_type=getattr(exc, "type", None),
            request_id=getattr(exc, "request_id", None),
        )
