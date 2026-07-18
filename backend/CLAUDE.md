# Backend — Claude Code guidance

See the root `CLAUDE.md` for the TDD workflow, commit conventions, and architecture overview.

## Structure

`backend/src/mira/`
- `server.py` — FastAPI app, lifespan (wires all services into `app.state`), mounts routers
- `config.py` — Settings (env vars: `ANTHROPIC_API_KEY`, `JWT_SECRET`, `MODEL`, DB path, prompts dir, `MIRA_ALLOWED_ORIGINS`, Docker settings)
- `rate_limit.py` — SlowAPI limiter singleton; login rate limit (10/min) + per-username exponential backoff (`auth/backoff.py`)
- `auth/` — JWT tokens (2h TTL, `token_version` revocation), bcrypt passwords, `require_auth`/`require_role` deps, user CRUD routes; `backoff.py` per-username delay state
- `ws/` — WebSocket route (`/ws`) with Origin allowlist check; connection manager (conv_id → sockets); frame dispatcher; `rate_limiter.py` per-user inter-message floor
- `orchestration/chat_service.py` — Core turn cycle: join/ownership, history fetch, persist, code run/emit, auto-greetings, auto-title, and the summarization pipeline trigger. `_dispatch_llm` resolves a `PersonaHandler` and delegates the turn; it no longer contains per-persona branches.
- `orchestration/handlers/` — one `PersonaHandler` per kind (`student`, `pair`, `broken_code`, `mentor` popup/standalone, `testout`); each owns its system prompt, tools, LLM call, and reply handling, reaching shared ChatService helpers via `DispatchContext.svc`
- `orchestration/tools/` — per-domain tool-schema constants + executor classes (`mentor.py`, `manager.py`, `pair.py`); `orchestration/streaming.py` — `ReplyStream`/`JsonReplyStream`; `orchestration/prompt_context.py` — shared system-prompt helpers
- `personas/` — `student`, `pair_coder`, `mentor`, `mentor_standalone`; `registry.py` maps conv_id prefix → persona kind; `prompt_loader.py` loads and renders `backend/prompts/**/*.md` templates (resolved by flat stem; see `backend/prompts/CLAUDE.md`)
- `exercise/` — Exercise CRUD routes; `GET /exercises/active-list?kind=` (student-facing, includes user-scoped exercises); `GET /exercises/custom-report` (manager); `Exercise` dataclass with `kind`, `mode`, `competence`, `starter_code`, `allow_student_reset`, `topics` (multi-topic text, `\n---\n` separated), `persona_names` (auto-derived from topics), `created_by_user_id`, `target_user_id`
- `conversations/` — `GET /conversations` (list by kind), `PATCH /conversations/{conv_id}` (title rename)
- `course/` — course-run/module/objective/material CRUD (`routes.py`), coverage/publish gate, indexing + objective-extraction pipelines, and the **AI module review** feature (design in `.scratch/module_review/design.md`): `module_review_service.py` (first background-spawn + poll pipeline; runs deterministic + aggregated checks then one `exercise_evidence` LLM call per exercise), `module_review_export.py` (pure markdown renderer), `module_review_fixes.py` (precondition-validated one-click fix registry), `module_review_fingerprint.py` (suppression identity). Its REST surface lives in the "Module reviews" section of `routes.py`, manager-gated
- `manager/` — `config_routes.py` (system config key-value store), `stats_routes.py` (usage summary + per-user detail), `user_routes.py` (role + preferred_name updates), `analytics_routes.py` + `analytics_service.py` (manager analytics surface, computed deterministically from learning-evidence/state tables — no manager-only LLM pass)
- `summarization/summarizer.py` — Post-session pipeline worker: extracts structured learning evidence into `learning_evidence_events` and writes a Markdown debug summary into `session_summaries`
- `storage/` — `sqlite.py` (async SQLite repo), `schema.sql` (auto-created on first connect), `exercise_repository.py`, `config_repository.py`, `profile_repository.py` (session summaries), `evidence_repository.py` (learning evidence events + objective states), `usage_repository.py` (daily per-user token tracking), `module_review_repository.py` (reviews, findings, per-module suppressions)
- `llm/` — provider-agnostic LLM stack. `base.py` defines the internal wire contract (`LLMRequest`/`LLMResponse`/`LLMUsage` dataclasses, Anthropic-shaped), the `LLMProvider` ABC, and the MIRA-level errors (`LLMProviderError`, `DailyCapExceededError`, `MaxTokensExceededError`). `service.py` — `LLMService`, injected everywhere as `llm`: MIRA policy only (per-call model/max_tokens overrides driven by system config; daily spend cap enforcement + per-user usage tracking; tool-use loop cap; `complete_with_tools()` runs the tool-use loop — call → execute tools → repeat until text response; both methods accept `cache=True` and `user_id`). `providers/anthropic.py` — `AnthropicProvider`, the **only** module allowed to `import anthropic`: translates a request to the SDK, places the explicit ephemeral `cache_control` breakpoints on the system prefix and second-to-last message when `cache=True`, streams, and wraps `anthropic.APIError` in `LLMProviderError`. Additional providers drop into `providers/`
- `execution/docker_runner.py` — Docker-based Python/Bash code runner with pre-warmed container pool; network-disabled, memory/CPU/PID limited, runs as nobody; 12 s timeout
- `export/` — ZIP builder; `GET /export/me` (own data), `GET /export/all` (manager, all users)

## Adding a new router

Mount it in `server.py`. If the router needs a service reference (e.g., a DB repo), wire it
through `app.state` in the lifespan function and inject via a FastAPI dependency.

## Adding a new conversation persona

Touch points (the per-persona turn flow now lives in its own handler class, not a
branch in `chat_service.py`):
1. Add the prefix pattern in `personas/registry.py` → `kind_for_conv_id()`
2. Create a prompt file under `backend/prompts/` (see `backend/prompts/CLAUDE.md`)
3. Add a `Persona` builder (`personas/<kind>.py`) and register it (kind → Persona)
   in `build_default_registry()`
4. Add a `PersonaHandler` subclass in `orchestration/handlers/<kind>.py` that owns
   the whole turn (build system prompt, pick tools, call the LLM with a
   `ReplyStream`/`JsonReplyStream` bridge, handle the reply), and register it (kind →
   handler) in `build_persona_handlers()`. `ChatService._dispatch_llm` resolves and
   delegates to it automatically — no ChatService edit needed.
5. If the persona has tools, add the schema dicts + an executor class in
   `orchestration/tools/<domain>.py` and offer them from the handler.

Task-specific prompt guidance that only applies in some sessions should be a
`<!--section:KEY-->` block in the prompt file (not always-on prose), with the `KEY` derived at the
render site from session-stable signals and passed via `loader.render(..., sections=...)`. See
`backend/prompts/CLAUDE.md` → "Conditional content".

`conv_id` prefix convention (from `registry.py` `kind_for_conv_id()`):
- `office_hours*` → student persona
- `mentor-standalone*` → mentor_standalone persona
- `mentor*` → mentor persona (checked after `mentor-standalone`)
- `pair*` → pair_coder persona
- `broken-code*` → broken_code persona
- `testout*` → testout (assessor) persona

## Testing Policy

- **Add a test** when you add a new function, class, or module with testable behavior, or a non-trivial code path.
- **Update existing tests** when you deliberately change the behavior of already-tested code.
- **Do not add a test** when the change is cosmetic, a silent structural refactor, or the file has no testable logic (config, prompt templates, migrations).

Tests live in `backend/tests/`, named `test_<module>.py`. Conventions:
- `pytest` + `pytest-asyncio` (`asyncio_mode = "auto"`)
- Descriptive test names: `test_<what>_<outcome>`
- Custom hand-written mocks over `unittest.mock`
- Integration tests preferred (real SQLite, real subprocesses); avoid heavy mocking
- Cover error/negative cases alongside the happy path
- Run with: `cd backend && uv run pytest`

## LLM API Conventions

### Prompt caching

All **conversation personas** (`student`, `pair_coder`, `mentor`, `mentor_standalone`) **must**
pass `cache=True` to `LLMService.complete()` or `complete_with_tools()`. Conversation
message lists grow with each turn, making them the primary beneficiaries of caching.

**Pipeline workers** (summarizer, course-setup pipelines) **must not** use `cache=True` — the
5-minute TTL is unlikely to yield savings at current usage levels.

`cache=True` does **not** use a top-level `cache_control` (that auto-anchors the one breakpoint on
the volatile final turn, so tool turns blow it away). Instead it places two explicit breakpoints —
on the last `system` block (caches the static `tools + system` prefix) and on the second-to-last
message (incremental conversation caching that skips the volatile last user turn carrying
`<session_context>`); see `_system_with_cache` / `_messages_with_cache` in `llm/providers/anthropic.py`.
For this to pay off across turns, tool exchanges must replay identically: `complete_with_tools`
surfaces each cycle via `on_tool_cycle`, and the handlers persist it as hidden `content_json` rows
(`persist_tool_cycle`) that `_history_entry` replays. If the signatures change, keep both the
explicit breakpoints and the structured tool-turn persistence.

### Structured output

Whenever an LLM call must return a specific format (JSON, schema-constrained), pass the schema
via the `output_config` parameter — do **not** rely on prompt instructions alone. `output_config`
enforces the format at the Anthropic API level. See `backend/src/mira/personas/pair_coder.py`
`RESPONSE_OUTPUT_CONFIG` for a reference example.
Docs: https://platform.claude.com/docs/en/build-with-claude/structured-outputs

## Key Conventions

- AI persona configs go in dedicated prompt files (`backend/prompts/`), not inline in code
- Code execution uses Docker (`execution/docker_runner.py`) with a pre-warmed container pool
