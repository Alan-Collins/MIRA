# Session 3 — Built-in OpenAI provider

Read `.scratch/additional_apis/00_overview.md` first. This session is **step 3 of 4** and
assumes sessions 1–2 are merged: `LLMProvider` ABC + registry + in-app selection exist, and
`AnthropicProvider` is the reference implementation in
`backend/src/mira/llm/providers/anthropic.py`.

## Task

Implement `backend/src/mira/llm/providers/openai.py` — `OpenAIProvider(LLMProvider)`,
registered as a built-in (`name = "openai"`) — translating MIRA's Anthropic-shaped internal
format (see overview, decision #2) to the OpenAI API and back. Add the `openai` dependency
with `cd backend && uv add openai`.

Consult the current API reference before writing code — do not code from memory:
https://developers.openai.com/api/reference/python (and the structured-outputs / streaming
guides linked from it). Pick the current mainstream general-purpose model as
`default_model` and verify current per-MTok pricing for the pricing table.

## API choice: Chat Completions

Use `AsyncOpenAI().chat.completions.create`, not the Responses API. Rationale (record it in
the module docstring): MIRA replays full stateless message lists each call, which maps 1:1;
and Chat Completions is the de-facto compatibility surface implemented by vLLM, Ollama,
LiteLLM proxies, and most in-house gateways — combined with `OPENAI_BASE_URL`, this one
provider likely covers Alan's institution's server too.

## Configuration (env-only, per approved decision)

- `OPENAI_API_KEY` — `is_configured()` checks this.
- `OPENAI_BASE_URL` — optional; pass to the client when set (the SDK also honors it natively;
  passing explicitly keeps behavior obvious).
- `MIRA_OPENAI_MODEL` — optional override of `default_model`.

## Translation spec (internal ⇄ OpenAI)

Request:

- `system` (`str | list[dict]`): flatten block lists by joining their `text` fields; emit a
  single leading `{"role": "system", "content": ...}` message. Strip any `cache_control`
  keys encountered anywhere (they may appear in replayed history — see footgun 1).
- `messages`:
  - string content → pass through.
  - list content, per block: `text` → plain content (or a text part); assistant `tool_use`
    blocks → `tool_calls: [{"id": ..., "type": "function", "function": {"name": ...,
    "arguments": json.dumps(input)}}]` on the assistant message; user-role `tool_result`
    blocks → `{"role": "tool", "tool_call_id": ..., "content": ...}` messages.
  - **Footgun 2 — multi-tool results:** Anthropic packs all `tool_result` blocks of a cycle
    into ONE user message; OpenAI requires one `role:"tool"` message **per** tool_call_id,
    emitted immediately after the assistant message that carried the calls, in order. Any
    other user text in that message (rare) becomes a separate user message after them.
- `tools`: `{name, description, input_schema}` → `{"type": "function", "function": {"name",
  "description", "parameters": input_schema}}`.
- `output_config` `{"format": {"type": "json_schema", "schema": ...}}` →
  `response_format={"type": "json_schema", "json_schema": {"name": "response", "schema": ...}}`.
  **Footgun 3 — strict mode:** only set `"strict": true` if you verify it against every
  schema MIRA passes (grep `output_config`/`OUTPUT_CONFIG` across `src/mira/`): strict
  requires `additionalProperties: false` and all properties `required` at every level. If
  any schema doesn't comply, ship non-strict and note it; do NOT edit persona schemas to
  chase strict mode.
- `cache` hint: ignored — OpenAI caches long shared prefixes automatically. No
  `cache_control` anywhere in the outbound payload.
- `max_tokens` → the current token-limit parameter per the API reference (the SDK has
  migrated this param name over time — check, don't assume `max_tokens` still works).

Response (`choices[0]`):

- `message.content` → `{"type": "text", "text": ...}` block (when non-empty).
- `message.tool_calls[*]` → `{"type": "tool_use", "id": ..., "name": function.name,
  "input": json.loads(function.arguments)}`. **Footgun 4:** `json.loads` of model-written
  arguments can fail — wrap and raise `LLMProviderError` with the offending payload snippet
  rather than a bare `JSONDecodeError`.
- `finish_reason` → `stop_reason`: `"stop"` → `"end_turn"`, `"tool_calls"` → `"tool_use"`,
  `"length"` → `"max_tokens"`, else pass through (the service only special-cases
  `"max_tokens"` and `"tool_use"`-detection via blocks, so unknowns are safe).
- `usage`: `prompt_tokens` → `input_tokens`, `completion_tokens` → `output_tokens`,
  `prompt_tokens_details.cached_tokens` → `cache_read_input_tokens` (0 when absent),
  `cache_creation_input_tokens = 0`.

Streaming (`on_delta` set): `stream=True` **plus `stream_options={"include_usage": true}`**
(otherwise no usage arrives and daily-cap accounting silently breaks — footgun 5). Forward
`delta.content` text via `on_delta` until the first `delta.tool_calls` chunk appears, then
stop forwarding (mirrors the Anthropic provider's suppression rule). Assemble the final
`LLMResponse` from accumulated chunks: concatenate text; merge tool-call fragments by their
`index` (ids/names arrive once, `arguments` arrive as string fragments to concatenate);
take `finish_reason` from the final choice chunk and usage from the usage chunk.

Errors: wrap the SDK's exception hierarchy (`openai.APIStatusError`, `openai.APIError`, and
connection/timeout variants — check current names) into `LLMProviderError`, preserving
status code, error type/message, and request id where available.

## Pricing

Extend `backend/src/mira/llm/pricing.py::resolve_rates` with entries for the OpenAI models
you expect (match by substring, like the existing haiku/sonnet logic) using pricing verified
from the docs. Keep the conservative-fallback philosophy documented in that module for
unknown names, and extend the module docstring to say the table now spans providers.
Cache-read rate: use OpenAI's cached-input discount; `cache_creation` rate: equal to input
(OpenAI doesn't bill cache writes separately).

## Tests (TDD — hand-written fakes per repo convention, no live API calls)

`tests/test_openai_provider.py` with a fake `AsyncOpenAI` (a small class exposing
`chat.completions.create` capturing kwargs and returning canned objects — build helpers, do
not use `MagicMock` for the response shapes):

- request translation: system flattening (str and block-list), tool schema mapping,
  multi-tool-result splitting **and ordering** (assistant tool_calls → tool messages →
  trailing user text), `cache_control` stripping from replayed history, response_format
  mapping, no cache params outbound.
- response translation: text-only, tool_calls (incl. arguments JSON parse failure →
  `LLMProviderError`), finish_reason table, usage mapping with and without
  `prompt_tokens_details`.
- streaming: deltas forwarded then suppressed at first tool_calls chunk; tool-call fragment
  assembly by index; usage captured from the trailing usage chunk; `include_usage` asserted
  in the outbound kwargs.
- round-trip: a two-cycle tool conversation in internal format translates out and the
  translated response re-enters the internal format the service persists (shape parity with
  the session-1 `content_json` shape test).
- registry: provider registered as built-in; `is_configured()` env behavior.

Optionally add a live smoke test marked skip-unless-`OPENAI_API_KEY` — keep it out of the
default run.

## Completion criteria

- Backend `uv run pytest` fully green; no frontend change needed (session 2's provider list
  picks OpenAI up automatically — verify `GET /manager/llm/providers` now includes it via
  the existing route test or a quick addition).
- `grep -rn "import openai\|from openai" backend/src/mira` matches only
  `llm/providers/openai.py`.
- `.env.example`: commented `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `MIRA_OPENAI_MODEL` lines.
- If `OPENAI_API_KEY` is available in the session environment, do a real end-to-end smoke:
  start the backend with `llm_provider=openai`, run one student chat turn and one mentor
  (tool-using) turn. If no key is available, say so explicitly in PROGRESS.md — do not claim
  live verification that didn't happen.
- Committed (`--author="Claude_Bot <claude_bot@anthropic.com>"`), PROGRESS.md updated
  (head-insert; read only the first ~40 lines).
