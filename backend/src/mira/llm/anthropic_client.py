"""Async Anthropic SDK wrapper — non-blocking inside the async handler."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from anthropic import AsyncAnthropic

logger = logging.getLogger(__name__)


class AnthropicClient:
    """Thin wrapper over ``AsyncAnthropic.messages.create``.

    ``prefill`` injects an assistant-role seed as the last message so the model
    continues from it; the returned text is prepended with the seed so the
    caller gets back a complete, well-formed string.
    """

    def __init__(self, *, api_key: str, model: str, max_tokens: int = 1024) -> None:
        self._client = AsyncAnthropic(api_key=api_key)
        self._model = model
        self._max_tokens = max_tokens

    async def complete(
        self,
        *,
        system: str,
        messages: list[dict[str, str]],
        output_config: dict | None = None,
        model: str | None = None,
        max_tokens: int | None = None,
        cache: bool = False,
    ) -> str:
        kwargs: dict = {}
        if output_config is not None:
            kwargs["output_config"] = output_config
        if cache:
            kwargs["cache_control"] = {"type": "ephemeral"}

        response = await self._client.messages.create(
            model=model or self._model,
            max_tokens=max_tokens or self._max_tokens,
            system=system,
            messages=messages,
            **kwargs,
        )

        return "".join(
            block.text for block in response.content if getattr(block, "type", None) == "text"
        )

    async def complete_with_tools(
        self,
        *,
        system: str,
        messages: list[dict],
        tools: list[dict],
        tool_executor: Callable[[str, dict], Awaitable[str]],
        model: str | None = None,
        max_tokens: int | None = None,
        cache: bool = False,
    ) -> str:
        """Complete with tool use support, executing tools until a final text response."""
        kwargs: dict = {}
        if cache:
            kwargs["cache_control"] = {"type": "ephemeral"}
        msgs = list(messages)
        while True:
            response = await self._client.messages.create(
                model=model or self._model,
                max_tokens=max_tokens or self._max_tokens,
                system=system,
                messages=msgs,
                tools=tools,
                **kwargs,
            )

            tool_use_blocks = [b for b in response.content if getattr(b, "type", None) == "tool_use"]
            if not tool_use_blocks:
                return "".join(
                    b.text for b in response.content if getattr(b, "type", None) == "text"
                )

            tool_results = []
            for block in tool_use_blocks:
                result = await tool_executor(block.name, block.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result,
                })

            msgs.append({"role": "assistant", "content": response.content})
            msgs.append({"role": "user", "content": tool_results})
