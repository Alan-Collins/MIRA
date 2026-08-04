# Writing a MIRA LLM provider plugin

This directory is scanned at backend startup. Drop a `*.py` file here that registers an
`LLMProvider` subclass and MIRA can route every LLM call through your institution's API —
no core code changes, no redeploy of MIRA itself.

You know your LLM API. You don't know MIRA. This guide is the bridge: it tells you exactly
what MIRA hands you, exactly what it wants back, and which corners bite.

> **Do you even need a plugin?** Probably not. Two built-in providers already cover most APIs:
>
> - **Self-hosted / local model** speaking the **OpenAI Chat Completions** wire format (vLLM,
>   Ollama, LiteLLM, most gateways do): select the built-in **OpenAI-compatible (local /
>   self-hosted)** provider and set `LOCAL_LLM_BASE_URL=http://your-server/v1` plus
>   `LOCAL_LLM_MODEL=<your-model>` (`LOCAL_LLM_API_KEY` is optional — local servers usually
>   ignore it). No plugin, no code.
> - **Real OpenAI** (the gpt-5.6 family): select the built-in **OpenAI** provider (the
>   `/v1/responses` API) and set `OPENAI_API_KEY`. It's the only path that does function tools
>   *and* reasoning together — Chat Completions can't on gpt-5.6, so don't use the local
>   provider for real OpenAI. (Advanced: that Responses provider also honors `OPENAI_BASE_URL`,
>   so you can point it at a proxy or gateway that implements `/v1/responses`.)
>
> Write a plugin only for an API that is *not* OpenAI-compatible.

---

## The 60-second version

1. Copy the skeleton: `cp _example_provider.py acme.py` (drop the leading underscore — files
   starting with `_` are skipped by the scanner; that's how the example stays inert).
2. Subclass `LLMProvider` and implement six things:
   `name` / `display_name` / `default_model` / `is_configured()` / `create()` / `generate()`.
3. Decorate the class with `@register_provider`.
4. Restart the backend.
5. Open **System Configuration → "LLM Provider & Model"** and select it.

```python
import os
from collections.abc import Awaitable, Callable
from typing import ClassVar

from mira.llm.base import LLMProvider, LLMProviderError, LLMRequest, LLMResponse, LLMUsage
from mira.llm.registry import register_provider


@register_provider
class AcmeProvider(LLMProvider):
    name: ClassVar[str] = "acme"                 # stable id stored in config
    display_name: ClassVar[str] = "Acme LLM"     # shown in the dropdown
    default_model: ClassVar[str] = "acme-medium"
    MODEL_TIERS: ClassVar[dict[str, str]] = {
        "fast": "acme-small",
        "balanced": "acme-medium",   # == default_model, by convention
        "best": "acme-large",
    }

    @classmethod
    def is_configured(cls) -> bool:
        return bool(os.environ.get("ACME_LLM_API_KEY"))

    @classmethod
    def create(cls) -> "LLMProvider":
        return cls(api_key=os.environ["ACME_LLM_API_KEY"])

    def __init__(self, *, api_key: str) -> None:
        self._api_key = api_key   # build your HTTP client / SDK here

    async def generate(
        self,
        request: LLMRequest,
        *,
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMResponse:
        ...   # translate → call once → translate back
```

The rest of this document is the detail behind those six members. `_example_provider.py` in
this directory is the same thing spelled out as runnable, TODO-marked code — copy that, not
the snippet above.

---

## Model tiers (how MIRA picks a model)

**MIRA does not select models per persona or per call.** A manager picks **one
deployment-wide quality tier** — `fast`, `balanced`, or `best` — in System Configuration
(config key `llm_model_tier`, default `balanced`). Every LLM call in the deployment —
student chat, mentor, *and* the background pipelines — uses that one tier.

Your provider maps the tier name to a concrete model id via the `MODEL_TIERS` class
attribute:

```python
MODEL_TIERS: ClassVar[dict[str, str]] = {
    "fast": "acme-small", "balanced": "acme-medium", "best": "acme-large"
}
```

- You **should** define all three tiers. The manager's dropdown shows the concrete model
  each tier resolves to on the active provider, so a full map is what makes the UI useful.
- If you **omit** `MODEL_TIERS` (or a specific tier), every missing tier falls back to
  `default_model`. A minimal plugin with only `default_model` is valid — it just serves the
  same model at every quality setting.
- `default_model` **should equal your `balanced` entry**. It's the last-resort model when
  neither a call site nor a tier resolves one.

The resolution logic lives in `LLMProvider.model_for_tier` / `tier_models` in
`mira/llm/base.py`; the built-in maps are in `mira/llm/providers/anthropic.py`
(`claude-haiku-4-5` / `claude-sonnet-4-6` / `claude-opus-4-8`) and
`mira/llm/providers/openai.py`. You never call these yourself — `LLMService` resolves the
tier and passes the concrete id in as `request.model`. Your `generate()` just uses
`request.model` verbatim.

### Reasoning effort

A manager also picks one deployment-wide reasoning effort (config key `llm_reasoning_effort`),
which arrives as `request.reasoning_effort` — `None`, or one of `minimal`/`low`/`medium`/`high`.
Most APIs have no such control, so **it is opt-in**:

```python
SUPPORTS_REASONING_EFFORT: ClassVar[bool] = True  # only if generate() applies it
```

Leave it at the inherited `False` unless your `generate()` really maps the value onto your API.
The flag drives the manager UI: when the selected provider doesn't support it, the "Reasoning
effort" selector is locked and labelled as unsupported rather than presenting a control that
does nothing. The saved value is left untouched, so it comes back if the manager switches to a
provider that does support it. `mira/llm/providers/openai_responses.py` is the reference
(`reasoning_effort` → `reasoning.effort`, omitted when `None`).

**Escape hatch:** a provider may offer its *own* exact-model pin, bypassing tiers (debugging /
forcing a specific build). Read the id from your own env var in `create()` and store it as
`self._model_pin`; the inherited `model_for_tier` then returns it for every tier, so
`request.model` is that id while your provider is the active one. Keep the pin provider-scoped —
there is deliberately no deployment-wide model setting, because a model id means nothing to a
provider that doesn't own it and would survive an in-app provider switch. See
`MIRA_ANTHROPIC_MODEL` / `MIRA_OPENAI_MODEL` / `LOCAL_LLM_MODEL` in the built-ins.

---

## The format contract

MIRA's internal wire format **is** the Anthropic message/content-block/tool shape. Every
call site already speaks it and tool exchanges are persisted and replayed in this shape, so
your provider's whole job is translating this ⇄ your API. Here's every shape you'll see.

### What you receive: `LLMRequest`

```python
@dataclass
class LLMRequest:
    model: str                              # concrete id, already tier-resolved — use as-is
    max_tokens: int
    messages: list[dict]                    # Anthropic-shaped (below)
    system: str | list[dict] | None = None  # str, list of text blocks, or absent
    tools: list[dict] | None = None         # Anthropic input_schema shape, or absent
    output_config: dict | None = None       # structured-output request, or absent
    cache: bool = False                     # a HINT; ignore if you have no cache control
```

**`messages`** — a list of `{"role": "user"|"assistant", "content": ...}`. `content` is
either a plain string or a list of typed blocks. The four block shapes:

```jsonc
// plain string content
{"role": "user", "content": "How do I reverse a list?"}

// text block(s)
{"role": "assistant", "content": [
  {"type": "text", "text": "Let me check the file."}
]}

// assistant asking to call a tool (tool_use)
{"role": "assistant", "content": [
  {"type": "text", "text": "Looking that up."},
  {"type": "tool_use", "id": "toolu_01A", "name": "read_file",
   "input": {"path": "main.py"}}
]}

// user turn carrying the tool's result (tool_result) — Anthropic packs
// ALL results for a turn into ONE user message
{"role": "user", "content": [
  {"type": "tool_result", "tool_use_id": "toolu_01A", "content": "print('hi')"}
]}
```

**`tools`** — Anthropic tool-schema shape. Note the key is `input_schema` (JSON Schema):

```jsonc
[{"name": "read_file",
  "description": "Read a source file.",
  "input_schema": {"type": "object",
                   "properties": {"path": {"type": "string"}},
                   "required": ["path"]}}]
```

**`output_config`** — structured-output request, Anthropic-shaped (see below).

### What you return: `LLMResponse`

```python
@dataclass
class LLMResponse:
    content: list[dict]   # plain Anthropic-shaped blocks — NEVER SDK objects
    stop_reason: str
    usage: LLMUsage
    model: str            # the concrete model that served the turn
```

`content` blocks are only ever `text` and `tool_use`, same shapes as above:

```jsonc
[{"type": "text", "text": "Here's the fix."},
 {"type": "tool_use", "id": "toolu_02B", "name": "run_code", "input": {"code": "..."}}]
```

These dicts get persisted to the DB and replayed on later turns verbatim, so they **must**
be plain JSON-able dicts, not SDK model objects. (Call `.model_dump(mode="json")` or
equivalent if your SDK hands you objects.)

**`stop_reason`** — MIRA reacts to exactly one value: `"max_tokens"`, which makes the
service raise `MaxTokensExceededError` (the response was cut short). It detects tool use by
scanning `content` for `tool_use` blocks, **not** from `stop_reason`. So: return
`"max_tokens"` when your API truncated on the output-length limit; for everything else, any
string is fine (`"end_turn"`, `"tool_use"`, or pass your API's value straight through — it's
harmless).

**`usage: LLMUsage`** — token accounting that feeds per-user daily caps:

```python
@dataclass
class LLMUsage:
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int = 0      # leave 0 unless your API bills cache reads
    cache_creation_input_tokens: int = 0  # leave 0 unless your API bills cache writes
```

Report what your API tells you. **If your API doesn't return token counts, report 0s** —
don't estimate. The daily-cap accounting then simply tracks raw input/output (the two cache
fields default to 0 and drop out of the weighting). Reporting wrong-but-nonzero numbers
silently corrupts students' daily budgets, which is worse than reporting nothing.

### Structured output (`output_config`)

When a call needs schema-constrained JSON (e.g. the summarizer), MIRA passes an
Anthropic-shaped `output_config`. It stays in the internal format; **you translate it** to
your API's equivalent, or drop it if your API can't constrain output:

```jsonc
{"format": {"type": "json_schema",
            "schema": {"type": "object", "properties": {...}, "required": [...]}}}
```

The OpenAI provider maps this to `response_format`. **Strict-mode caveat:** OpenAI's *strict*
json_schema mode requires `additionalProperties: false` and every property required at every
level, and forbids keywords like `minLength` — which MIRA's own schemas use. The built-in
OpenAI provider therefore ships **non-strict** on purpose. If your API has a similar strict
mode, expect the same friction; non-strict is the safe default.

---

## Semantics that are easy to get wrong

- **Streaming is optional — skip it first.** Implement `generate()` ignoring the `on_delta`
  argument entirely. Everything works: chat, tools, pipelines — you just don't get live
  token-by-token typing in the UI (the reply appears when the turn completes). Add streaming
  later, once the non-streaming path is solid.

- **When you DO stream: stop forwarding at the first tool call.** Forward text deltas
  through `on_delta` optimistically, but the moment a `tool_use` block begins in the stream,
  **stop calling `on_delta`** for the rest of that turn. Any preamble text already forwarded
  is kept and finalized by the service; the tool iteration's later text must not leak to the
  user as if it were the final answer. See `_stream` / `_stream_message` in the built-in
  providers for the `tool_seen` flag pattern.

- **`generate()` is exactly ONE turn. Never loop over tools yourself.** When the model asks
  for a tool, you return the `tool_use` blocks and stop. `LLMService` executes the tools,
  appends the results, and calls `generate()` again. It owns the loop so that daily-cap
  checks, `on_tool_cycle` persistence, and the loop-iteration cap stay provider-independent.
  A provider that runs its own tool loop breaks all three.

- **The `cache` hint is ignorable.** `request.cache` is True for conversation personas
  (their history grows every turn, so prompt caching pays off) and False for one-shot
  pipeline workers. If your API has no explicit prompt-cache control, **ignore it** — many
  APIs (OpenAI included) cache shared prefixes automatically. Only act on it if your API
  exposes cache breakpoints (as Anthropic's does). Whatever you do, replayed identical
  prefixes are what make any caching work, and MIRA guarantees them by replaying persisted
  tool cycles unchanged — you get that for free.

- **Every failure must be `LLMProviderError`.** Nothing outside `mira/llm/providers/` (or
  this plugin dir) imports a vendor SDK or `httpx`, so callers guard on `LLMProviderError`
  alone. Catch your API's / client's exceptions in `generate()` and re-raise as
  `LLMProviderError(message, status_code=..., error_type=..., request_id=...)`. All keyword
  fields are optional but logged — fill what you have. Let unexpected programming errors
  (e.g. `KeyError` from a translation bug) propagate; wrap only *transport/API* failures.

---

## Configuration & secrets

- **Keys come from the environment only.** MIRA never stores API keys in its database or
  accepts them in the UI — the manager UI only *shows* whether a provider `is_configured()`.
  Read your key(s) from `os.environ` in `is_configured()` (presence check) and `create()`
  (actual construction). `create()` is only called after `is_configured()` returns True, so
  it may assume the env is present.
- **Pick collision-proof env var names** — prefix them with your institution
  (`ACME_LLM_API_KEY`, `ACME_LLM_BASE_URL`). Document them in your deployment's `.env`.
- **The `_` skip rule:** the scanner imports every `*.py` here whose name does **not** start
  with an underscore. `_example_provider.py` is skipped for exactly this reason. Don't name
  your real plugin with a leading underscore, and use it for any helper modules you want the
  scanner to ignore.
- **One bad plugin can't take down the server.** A module that raises on import is logged
  with a traceback and skipped; the rest load and the server starts. Check the startup logs
  (`loaded LLM provider '<name>' from <file>`) to confirm yours registered.

### Reference implementation

`mira/llm/providers/openai.py` is the provider to study when you hit the hard parts. It
works out, against a real non-Anthropic API:

- flattening `system` (str or block list) into a single leading message;
- assistant `tool_use` → `tool_calls`, and the fiddly rule that user `tool_result` blocks
  become **one `role:"tool"` message per result** (OpenAI wants one per `tool_call_id`,
  right after the assistant message that made the calls — Anthropic packs them into one);
- `input_schema` → `function.parameters` for tools;
- `output_config` → `response_format` (non-strict);
- streaming with the stop-at-first-tool-call rule and `include_usage`;
- mapping finish reasons and usage, and wrapping SDK errors.

---

## Git hygiene for this directory

Real plugins are per-deployment local state and **should not** be committed to the MIRA
repo. The repo's `.gitignore` ignores everything here except the shipped example:

```gitignore
backend/llm_providers/*.py
!backend/llm_providers/_example_provider.py
```

So `_example_provider.py` and this `README.md` are tracked; your `acme.py` is invisible to
git and won't clutter `git status`. If you *do* want your plugin under version control, keep
it in your own deployment repo (or force-add it with `git add -f`), not in MIRA's tree.

---

## Verifying your plugin

1. Set your env vars and restart the backend. Watch for
   `loaded LLM provider '<name>' from <file>` in the logs.
2. `GET /manager/llm/providers` (or the System Configuration screen) should list your
   provider with `configured: true`.
3. Select it, send one chat turn, and confirm the log line
   `LLM call label=... model=<your-model> in=<n> out=<n>` appears with sane token counts.
4. If it uses tools, drive a mentor turn; if you skipped streaming, confirm replies still
   arrive (just not incrementally).
