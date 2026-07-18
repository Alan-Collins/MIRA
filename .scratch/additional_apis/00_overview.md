# Multi-provider LLM support — design & implementation plan

Status: **design approved by Alan, 2026-07-17**. Not yet implemented.

## Goal

Let a MIRA deployment use an LLM API other than Anthropic's: OpenAI, an OpenAI-compatible
in-house server, or a fully custom institutional API. Anthropic and OpenAI ship as built-in
providers; anything else is a drop-in Python plugin.

## Decisions already made (do not re-litigate)

These were put to Alan explicitly and approved:

1. **API keys: env vars only.** Each provider reads its own env vars (`ANTHROPIC_API_KEY`,
   `OPENAI_API_KEY`, plugin-defined). Keys are never stored in the DB or entered in-app. The
   manager UI only *shows* whether a provider is configured.
2. **Internal wire format: Anthropic-shaped.** The current Anthropic message/content-block/tool
   shapes are declared MIRA's internal format. Rationale: tool cycles are already persisted in
   the DB (`content_json` rows) in this shape and replayed into later requests; all 20+ call
   sites already speak it. Zero migration, zero call-site churn. Non-Anthropic providers
   translate to/from it. The Anthropic provider is nearly a pass-through.
3. **Provider selection: in-app, deployment-wide.** One active provider, chosen by a manager in
   SystemConfigView (config key `llm_provider`), resolved per-call from the config repo so
   switching needs no restart. No per-persona provider mixing.
4. **Plugin discovery: drop-in directory.** A configurable dir (`MIRA_LLM_PROVIDER_DIR`,
   default `backend/llm_providers/`) scanned at startup; each module registers a provider
   class. This is arbitrary code execution by design — acceptable because only the server
   operator can write there. Files starting with `_` are skipped (used for the shipped example).

## Current state (verified 2026-07-17)

- The only SDK touchpoint is `backend/src/mira/llm/anthropic_client.py`
  (`AnthropicClient.complete()` / `.complete_with_tools()`), injected as `llm` into every
  service from `server.py`'s lifespan (line ~180).
- `AnthropicClient` mixes **MIRA policy** (daily token caps via `usage_repo` + config weights,
  usage recording, `trace_llm_call`, tool-loop iteration cap from config) with **API
  transport** (param assembly, cache breakpoints, streaming, SDK error handling).
- Anthropic-specific leaks:
  - `cache=True` → explicit `cache_control` breakpoints (`_system_with_cache`,
    `_messages_with_cache`). OpenAI caches automatically; this becomes a provider hint.
  - `output_config` → Anthropic structured-outputs dict (see
    `personas/pair_coder.py::RESPONSE_OUTPUT_CONFIG`); OpenAI translates to `response_format`.
  - Tool schemas use Anthropic `input_schema`; OpenAI uses `function.parameters`.
  - Usage fields `cache_read_input_tokens` / `cache_creation_input_tokens` feed the daily-cap
    weighting (`_is_over_cap`) and `llm/pricing.py`.
  - `from anthropic import APIError` is caught in `orchestration/chat_service.py` and
    `ws/routes.py` (retry/backoff and user-notice paths).
  - Type hint `AnthropicClient` appears in: `server.py`, `orchestration/chat_service.py`,
    `orchestration/tools/mentor.py`, `summarization/summarizer.py`, `exercise/drafter.py`,
    `course/{assignment_digest,objective_extraction,material_indexing,module_review}_service.py`.
- Per-persona models are already manager-configurable via system-config keys
  (`student_model`, `pair_coder_model`, …) read by `ChatService._model_for()`; the frontend
  hides them in `SystemConfigView.tsx` `HIDDEN_KEYS`.
- Existing tests: `backend/tests/test_anthropic_client.py` (722 lines) and
  `test_daily_cap.py` (376 lines) construct `AnthropicClient` directly with a patched SDK.

## Target architecture

```
call sites (handlers, pipelines)          — unchanged signatures
        │  complete() / complete_with_tools()
        ▼
mira/llm/service.py      LLMService       — MIRA policy: daily caps, usage recording,
        │                                   trace logging, tool-use loop + callbacks,
        │                                   per-call provider resolution (config repo)
        │  generate(LLMRequest, on_delta) -> LLMResponse
        ▼
mira/llm/base.py         LLMProvider ABC  — + LLMRequest/LLMResponse/LLMUsage dataclasses,
        │                                   LLMProviderError
        ├─ mira/llm/providers/anthropic.py  (built-in; cache breakpoints live here)
        ├─ mira/llm/providers/openai.py     (built-in; Chat Completions + base_url override,
        │                                    which also covers OpenAI-compatible in-house servers)
        └─ <MIRA_LLM_PROVIDER_DIR>/*.py     (drop-in plugins via mira/llm/registry.py)
```

Key contract points (full details in the session prompts):

- `LLMRequest`: `model`, `max_tokens`, `messages` (Anthropic-shaped dicts), `system`
  (`str | list[dict] | None`), `tools` (Anthropic schemas) or `None`, `output_config` or
  `None`, `cache: bool` (hint — providers without prompt-caching control ignore it).
- `LLMResponse`: `content` (list of plain Anthropic-shaped block dicts — `text` /
  `tool_use`), `stop_reason` (`"end_turn" | "tool_use" | "max_tokens" | ...`),
  `usage: LLMUsage`, `model: str`.
- `LLMUsage`: `input_tokens`, `output_tokens`, `cache_read_input_tokens=0`,
  `cache_creation_input_tokens=0`.
- Providers implement **one turn** (`generate`); the **tool loop stays in `LLMService`** so
  cap checks, `on_tool_cycle` persistence, and the loop cap are provider-independent.
- Streaming: `generate(..., on_delta=cb)` forwards text deltas; once a tool call starts in
  the stream, forwarding stops (preamble semantics preserved; `on_preamble` stays in the
  service).
- Errors: providers raise `LLMProviderError(message, status_code=, error_type=,
  request_id=)`; nothing outside `mira/llm/providers/` imports a vendor SDK.

## Session plan

Each session is one Claude Code run, sized to fit comfortably. Run them in order; each
assumes the previous ones are merged. Prompts are self-contained — paste the file as the
session's task.

| # | File | Scope |
|---|------|-------|
| 1 | `01_provider_abstraction.md` | Pure refactor: split `AnthropicClient` into `LLMService` + `LLMProvider` ABC + `AnthropicProvider`. No behavior change. |
| 2 | `02_registry_and_selection.md` | Provider registry, drop-in discovery dir, in-app active-provider selection (REST + SystemConfigView). |
| 3 | `03_openai_provider.md` | Built-in OpenAI provider: translation, streaming, tools, structured output, usage, pricing. |
| 4 | `04_docs_and_verification.md` | Plugin author guide + example skeleton, README/.env.example/CLAUDE.md updates, end-to-end verification. |

## Conventions every session must follow

- Read root `CLAUDE.md` and `backend/CLAUDE.md` first (plus `frontend/CLAUDE.md` for
  session 2). TDD: red → green → full suite. Custom hand-written mocks over
  `unittest.mock` for new tests.
- Commit completed units with `--author="Claude_Bot <claude_bot@anthropic.com>"`; update
  `PROGRESS.md` (read only the first ~40 lines, insert a new section right under
  `# Progress`) before stopping.
- Backend tests: `cd backend && uv run pytest`. Frontend:
  `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`.
- Do not change WebSocket protocol shapes or DB schema — nothing in this plan needs either
  (that is the point of decision #2).
