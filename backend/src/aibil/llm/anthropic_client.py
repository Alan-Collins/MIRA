"""Async Anthropic SDK wrapper — non-blocking inside the async handler."""

from __future__ import annotations

import logging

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
        prefill: str | None = None,
        model: str | None = None,
        max_tokens: int | None = None,
    ) -> str:
        payload = list(messages)
        if prefill is not None:
            payload.append({"role": "assistant", "content": prefill})

        response = await self._client.messages.create(
            model=model or self._model,
            max_tokens=max_tokens or self._max_tokens,
            system=system,
            messages=payload,
        )

        text = "".join(
            block.text for block in response.content if getattr(block, "type", None) == "text"
        )
        return (prefill or "") + text
