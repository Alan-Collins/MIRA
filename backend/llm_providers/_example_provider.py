"""Example drop-in LLM provider — copy me, rename WITHOUT the leading underscore.

This file ships with MIRA as a reference. The leading underscore means the
plugin scanner (``mira.llm.registry.load_external_providers``) skips it, so it is
never actually registered. To wire up your institution's LLM API:

    1. Copy this file next to it:   cp _example_provider.py acme.py
    2. Rename the class + ``name``, fill in every ``TODO`` below.
    3. Restart the backend.
    4. Pick it in System Configuration → "LLM Provider & Model".

You are implementing MIRA's provider contract: translate one ``LLMRequest`` (in
MIRA's internal, Anthropic-shaped wire format) into your API's request, make
**exactly one** model call, and translate the reply back into an ``LLMResponse``.
The policy layer around you — daily token caps, usage recording, the tool-use
loop, streaming callbacks — lives in ``LLMService`` and is provider-independent.
Do NOT loop over tool calls here; ``generate`` is a single turn.

See ``backend/llm_providers/README.md`` for the full format contract with JSON
examples, and ``mira/llm/providers/openai.py`` for a complete, production
translation reference (the hardest part — tool_use/tool_result mapping — is
worked out there).

``httpx`` is used below as a stand-in HTTP client; it ships transitively with
the backend (Anthropic/OpenAI/FastAPI all depend on it) so it always imports.
Swap in your institution's own SDK if you have one.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from typing import ClassVar

import httpx

# These five imports are the ENTIRE surface a provider depends on. Nothing here
# reaches into a vendor SDK, so your plugin stays decoupled from MIRA internals.
from mira.llm.base import (
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    LLMUsage,
)
from mira.llm.registry import register_provider


# TODO: point this at your API. Read it from the environment so no secret or
# deployment-specific URL is ever committed. Pick env var names unlikely to
# collide (prefix them with your institution).
_API_KEY_ENV = "ACME_LLM_API_KEY"
_BASE_URL_ENV = "ACME_LLM_BASE_URL"
_DEFAULT_BASE_URL = "https://llm.acme.example/v1"


@register_provider  # <-- registers this class at import time. Keep the decorator.
class ExampleProvider(LLMProvider):
    """TODO: rename to your institution (e.g. ``AcmeProvider``)."""

    # --- Identity (all required) --------------------------------------------
    # ``name`` is the stable id stored in system config (config key
    # ``llm_provider``); keep it constant once deployed. ``display_name`` is what
    # the manager sees in the dropdown.
    name: ClassVar[str] = "example"  # TODO: e.g. "acme"
    display_name: ClassVar[str] = "Example (rename me)"  # TODO: e.g. "Acme In-House LLM"

    # Last-resort model when no tier resolves one. By convention == the
    # "balanced" tier below.
    default_model: ClassVar[str] = "acme-medium"  # TODO

    # Quality tier -> concrete model id. MIRA selects ONE tier deployment-wide
    # (fast/balanced/best, system-config key ``llm_model_tier``); the manager
    # never picks a raw model. You SHOULD define all three. If you omit this
    # map entirely, every tier falls back to ``default_model`` (a minimal plugin
    # is allowed to do that). For a debugging escape hatch, read your own env var
    # in ``create()`` into ``self._model_pin`` — that pins one exact model of
    # YOURS, bypassing tiers while this provider is active.
    MODEL_TIERS: ClassVar[dict[str, str]] = {
        "fast": "acme-small",       # TODO: cheapest/fastest
        "balanced": "acme-medium",  # TODO: == default_model
        "best": "acme-large",       # TODO: strongest
    }

    # Set True ONLY if ``generate()`` below actually applies
    # ``request.reasoning_effort``. It defaults to False, which makes the
    # manager UI lock its "Reasoning effort" selector while this provider is
    # selected — better an honestly disabled control than one that silently
    # does nothing.
    SUPPORTS_REASONING_EFFORT: ClassVar[bool] = False  # TODO

    def __init__(self, *, api_key: str, base_url: str) -> None:
        # One long-lived async client per provider instance (the registry builds
        # exactly one instance per provider and caches it).
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=60.0,
        )

    # --- Configuration (both required, both classmethods) -------------------

    @classmethod
    def is_configured(cls) -> bool:
        """True when the required env is present. Called WITHOUT instantiating,
        so it must not touch anything but the environment (the manager UI shows
        the result; the service guards on it before selecting this provider)."""
        return bool(os.environ.get(_API_KEY_ENV))

    @classmethod
    def create(cls) -> "LLMProvider":
        """Build an instance from env. Only ever called when ``is_configured()``
        is true, so ``os.environ[...]`` is safe here."""
        return cls(
            api_key=os.environ[_API_KEY_ENV],
            base_url=os.environ.get(_BASE_URL_ENV, _DEFAULT_BASE_URL),
        )

    # --- The one method that does the work ----------------------------------

    async def generate(
        self,
        request: LLMRequest,
        *,
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMResponse:
        """Run ONE turn and return its result.

        ``on_delta`` is optional. Ignore it to start: everything works
        non-streaming, just without live typing. Implement streaming later (see
        the README's "Streaming" section and the rule about stopping forwarding
        once a tool call begins).
        """
        payload = self._translate_request(request)
        try:
            http_response = await self._client.post("/chat", json=payload)
            http_response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            # TODO: pull your API's real error fields out of exc.response.json().
            raise LLMProviderError(
                f"Acme LLM request failed: {exc}",
                status_code=exc.response.status_code,
                error_type="http_error",
                request_id=exc.response.headers.get("x-request-id"),
            ) from exc
        except httpx.HTTPError as exc:
            # Timeouts, connection errors, etc. EVERY failure that crosses this
            # boundary MUST be an LLMProviderError — nothing outside providers
            # knows about httpx.
            raise LLMProviderError(f"Acme LLM transport error: {exc}") from exc

        return self._translate_response(http_response.json())

    # --- Translation: MIRA internal format <-> your API ---------------------

    def _translate_request(self, request: LLMRequest) -> dict:
        """MIRA ``LLMRequest`` -> your API's request body.

        ``request.messages`` are Anthropic-shaped dicts; ``request.system`` is a
        str, a list of text blocks, or None; ``request.tools`` use the Anthropic
        ``input_schema`` shape or is None; ``request.cache`` is a hint you may
        ignore. Reshape all of this to whatever your API expects.
        """
        body: dict = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            # TODO: translate messages/system/tools to your API's schema. The
            # tool_use/tool_result mapping is the subtle part — study
            # mira/llm/providers/openai.py, which handles it end to end.
            "messages": request.messages,
        }
        if request.system is not None:
            body["system"] = request.system
        if request.tools is not None:
            body["tools"] = request.tools
        if request.output_config is not None:
            # TODO: translate MIRA's Anthropic-shaped output_config (structured
            # output) to your API's equivalent, or drop it if unsupported.
            body["output_config"] = request.output_config
        # request.cache is deliberately not forwarded here: this example API has
        # no explicit cache control. Providers that do (like Anthropic) act on it.
        return body

    def _translate_response(self, data: dict) -> LLMResponse:
        """Your API's response -> MIRA ``LLMResponse``.

        ``content`` MUST be a list of plain Anthropic-shaped block dicts —
        ``{"type": "text", "text": ...}`` and/or
        ``{"type": "tool_use", "id": ..., "name": ..., "input": {...}}`` — never
        SDK objects (they get persisted and replayed verbatim).
        """
        # TODO: map your API's reply blocks to text / tool_use blocks.
        content: list[dict] = [
            {"type": "text", "text": data.get("text", "")},
        ]

        # TODO: map your API's finish/stop signal. The service only special-cases
        # "max_tokens" (it raises MaxTokensExceededError) and detects tool use by
        # scanning content for tool_use blocks, so any other value is harmless —
        # pass it through. Return "max_tokens" when your API truncated on length.
        stop_reason = data.get("stop_reason", "end_turn")

        # TODO: map token usage. Report what you know; unknown fields -> 0. The
        # daily-cap accounting then tracks raw input/output only (cache fields
        # default to 0). Wrong-but-nonzero numbers corrupt users' daily budgets.
        usage_in = data.get("usage", {})
        usage = LLMUsage(
            input_tokens=usage_in.get("input_tokens", 0),
            output_tokens=usage_in.get("output_tokens", 0),
            # Leave these 0 unless your API bills prompt-cache reads/writes.
            cache_read_input_tokens=0,
            cache_creation_input_tokens=0,
        )

        return LLMResponse(
            content=content,
            stop_reason=stop_reason,
            usage=usage,
            # Prefer the model id your API echoes back; fall back to default.
            model=data.get("model") or self.default_model,
        )
