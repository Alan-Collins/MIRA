"""Pure translation helpers shared by the two OpenAI providers.

Both ``openai.py`` (Chat Completions) and ``openai_responses.py`` (Responses)
translate MIRA's internal, Anthropic-shaped ``LLMRequest`` to an OpenAI wire
format. The *request/response envelopes* differ between the two APIs, but a
handful of block-level conversions are identical: flattening the system prompt,
reducing ``tool_result`` content to a string, stripping ``cache_control``, and
parsing model-written tool-call arguments. They live here so neither provider
reaches into the other's module privates.

The leading underscore keeps this module out of any provider-discovery scan (it
is imported explicitly by the two provider modules, never auto-loaded).
"""

from __future__ import annotations

import json

from ..base import LLMProviderError, LLMUsage


def build_usage(
    *,
    total_input_tokens: int,
    output_tokens: int,
    cached_tokens: int,
    cache_write_tokens: int = 0,
    reasoning_tokens: int = 0,
) -> LLMUsage:
    """Map an OpenAI *inclusive* input total onto MIRA's disjoint ``LLMUsage``.

    Both OpenAI surfaces report cached tokens as a **subset** of the input total
    (``usage.input_tokens`` on Responses, ``usage.prompt_tokens`` on Chat
    Completions), whereas ``LLMUsage.input_tokens`` means *uncached* input. Pass
    the raw total here and the cached half is subtracted exactly once, so the
    daily cap and the spend estimate stop billing cached tokens at both the full
    input rate and the cached rate.

    ``cache_write_tokens`` is the same shape of figure. On gpt-5.6 and later
    model families, cache writes are **billable** and Standard deployments report
    them alongside the cached count; earlier models, and PTU-M deployments, do
    not report the field at all and pass 0. Like the cached half it is a subset
    of the inclusive total, so it is subtracted too — left in, a billable write
    would be priced at the full input rate *and* be invisible in spend reporting.

    A cached count exceeding the total is malformed; clamp rather than emit a
    negative that would silently credit a user's daily cap.
    """
    return LLMUsage(
        input_tokens=max(0, total_input_tokens - cached_tokens - cache_write_tokens),
        output_tokens=output_tokens,
        cache_read_input_tokens=cached_tokens,
        cache_creation_input_tokens=cache_write_tokens,
        reasoning_tokens=reasoning_tokens,
    )


def strip_cache_control(block: dict) -> dict:
    """Return a copy of ``block`` without a ``cache_control`` key.

    MIRA's Anthropic-shaped history may carry ``cache_control`` on replayed
    blocks; no OpenAI API accepts it, so drop it at translation time.
    """
    if "cache_control" not in block:
        return block
    return {k: v for k, v in block.items() if k != "cache_control"}


def flatten_system(system: str | list[dict] | None) -> str | None:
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


def content_to_text(content: object) -> str:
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


def parse_arguments(raw: str | None, *, tool_name: str | None) -> dict:
    """Parse model-written tool-call arguments, wrapping failures.

    A model can emit malformed JSON; surface it as an ``LLMProviderError`` so the
    service layer handles it like any other API failure rather than crashing.
    """
    try:
        return json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        snippet = (raw or "")[:200]
        raise LLMProviderError(
            f"OpenAI tool call {tool_name!r} returned unparseable JSON "
            f"arguments: {snippet!r}",
            error_type="invalid_tool_arguments",
        ) from exc
