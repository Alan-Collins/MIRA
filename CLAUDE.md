# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Working Protocol

- Maintain a PROGRESS.md file tracking: completed tasks ✅, current task 🔄, next tasks 📋
- Update it before every stopping point
- Never consider a session complete without updating this file

## Running the Application

```bash
# Backend
cd backend
cp .env.example .env          # set ANTHROPIC_API_KEY
uv sync
uv run uvicorn mira.server:app --host localhost --port 8765 --reload

# Frontend (separate terminal)
cd frontend
npm install
npm run dev                   # Vite dev server on http://localhost:5173
```

Dependencies: `uv` for Python (`backend/`), `npm` for Node (`frontend/`). Tests: `cd backend && uv run pytest` / `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`.

**Prompt template changes require a backend restart.** `--reload` only watches `.py` files. `PromptLoader` caches each `docs/prompts/*.md` file at first access, so edits to prompt templates are not picked up by a running process — restart the backend manually after any template change.

## Architecture

MIRA (Mentored Interactive Roleplay Assistant) is an educational web app where students practice CS concepts by interacting with AI personas in role-playing scenarios. A FastAPI/uvicorn backend mediates between the React frontend and the Claude API over WebSocket.

### Communication Flow

```
Browser (React/Vite) <-> WebSocket (`/ws`)   <-> FastAPI backend <-> Claude API (async anthropic SDK)
                     <-> HTTP REST endpoints  <-> FastAPI backend <-> SQLite
```

WebSocket messages are JSON objects defined in `backend/src/mira/ws/protocol.py` (Pydantic) and mirrored in `frontend/src/lib/protocol.ts` (TypeScript discriminated unions). Session routing uses `conv_id`; mentor sessions carry a `parent_conv_id` FK. Conversation history is persisted in SQLite and replayed to the client on reconnect via `history_snapshot`.

HTTP endpoints handle auth (JWT tokens), exercise/user CRUD, conversation metadata, manager stats, system config, and data export. The token is passed in the `Authorization` header for HTTP and as a `?token=` query param for WebSocket. Two roles exist: `user` (student) and `manager` (admin).

### LLM Roles

Two categories of LLM calls exist in the backend:

- **Conversation personas** — `student`, `pair_coder`, `mentor`, `mentor_standalone`: interactive AI characters that drive live multi-turn sessions. Their message list grows with each turn.
- **Pipeline workers** — `summarizer`, `profile_screener`: single-shot background LLM calls that process data between sessions; not part of a live conversation turn cycle.

### Structure

**Backend** `backend/src/mira/`
- `server.py` — FastAPI app, lifespan (wires all services into `app.state`), mounts routers
- `config.py` — Settings (env vars: `ANTHROPIC_API_KEY`, `JWT_SECRET`, `MODEL`, DB path, prompts dir, `MIRA_ALLOWED_ORIGINS`, Docker settings)
- `rate_limit.py` — SlowAPI limiter singleton; login rate limit (10/min) + per-username exponential backoff (`auth/backoff.py`)
- `auth/` — JWT tokens (2h TTL, `token_version` revocation), bcrypt passwords, `require_auth`/`require_role` deps, user CRUD routes; `backoff.py` per-username delay state
- `ws/` — WebSocket route (`/ws`) with Origin allowlist check; connection manager (conv_id → sockets); frame dispatcher; `rate_limiter.py` per-user inter-message floor
- `orchestration/chat_service.py` — Core turn cycle: history fetch → LLM → persist → emit; handles all four conversation personas and the summarization pipeline trigger
- `personas/` — `student`, `pair_coder`, `mentor`, `mentor_standalone`; `registry.py` maps conv_id prefix → persona kind; `prompt_loader.py` loads and renders `docs/prompts/*.md` templates
- `exercise/` — Exercise CRUD routes; `GET /exercises/active-list?kind=` (student-facing, includes user-scoped exercises); `GET /exercises/custom-report` (manager); `Exercise` dataclass with `kind`, `mode`, `competence`, `starter_code`, `allow_student_reset`, `is_active`, `topics` (multi-topic text, `\n---\n` separated), `persona_names` (auto-derived from topics), `created_by_user_id`, `target_user_id`
- `conversations/` — `GET /conversations` (list by kind), `PATCH /conversations/{conv_id}` (title rename)
- `manager/` — `config_routes.py` (system config key-value store), `stats_routes.py` (usage summary + per-user detail), `user_routes.py` (role updates, learning profile view)
- `summarization/summarizer.py` — Three-step pipeline worker: summarize session → merge per-persona profile → rebuild unified profile; includes LLM screening pass before profile persistence
- `storage/` — `sqlite.py` (async SQLite repo), `schema.sql` (auto-created on first connect), `exercise_repository.py`, `config_repository.py`, `profile_repository.py` (learning profiles + session summaries), `usage_repository.py` (daily per-user token tracking)
- `llm/anthropic_client.py` — Thin `AsyncAnthropic` wrapper; per-call model/max_tokens overrides driven by system config; daily spend cap enforcement and per-user usage tracking; tool-use loop cap; `complete_with_tools()` implements the Claude tool-use loop (call → execute tools → repeat until text response); both methods accept `cache=True` (sets ephemeral `cache_control`) and `user_id` for cap checking
- `execution/docker_runner.py` — Docker-based Python/Bash code runner with pre-warmed container pool; network-disabled, memory/CPU/PID limited, runs as nobody; 12 s timeout
- `export/` — ZIP builder; `GET /export/me` (own data), `GET /export/all` (manager, all users)

**Frontend** `frontend/src/`
- `App.tsx` — Custom event-based router (`mira:navigate`); no React Router library
- `views/` — `LoginView`, `UserHomeView`, `ManagerHomeView`, `MainView` (TA office hours), `PairCodingView`, `MentorStandaloneView`, `MentorView` (popup), `ExerciseConfigView`, `UserManagementView`, `SystemConfigView`, `ReportingView`, `SettingsView`, `ExerciseListView` (exercise selector with custom-exercise badge), `PersonaSelectView` (per-topic TA persona chooser), `ModeSelectView` (driver/navigator chooser)
- `hooks/useWebSocket.ts` — WebSocket with 3 s auto-reconnect; token passed as URL query param
- `hooks/useChatHistory.ts` — Chat message state; `seedFromHistory`, `appendUniqueSystem`
- `lib/protocol.ts` — TypeScript discriminated unions mirroring `ws/protocol.py`
- `lib/auth.ts` — localStorage token/role/username helpers
- `lib/convId.ts` — localStorage session ID management with three keying strategies: per-exercise (`getOrCreateConvId`), per-persona for TA office hours (`getOrCreateConvIdForPersona`, key: exerciseId × topicIndex × updatedAt), per-mode for pair coding (`getOrCreateConvIdForPair`, key: exerciseId × mode × updatedAt); exercise version changes detected via `updatedAt` in the key
- `lib/navigate.ts` — `navigate(route, state?)` dispatches `mira:navigate` custom event with optional route state; `App.tsx` reads `routeState` and passes it to views
- `components/` — `TopBar`, `ManagerBanner`, `code/` (CodePanel, EditableCodePanel, DiffView, SourceView), `chat/` (ChatPanel, MessageList, MessageBubble, ChatInput), `terminal/TerminalPanel`, `mentor/` (MentorButton, ConversationSidebar)
- `styles/` — Per-view CSS files all imported in `index.css`; design tokens in `tokens.css`

### Learning Profile Markers

Prompt templates in `docs/prompts/` (`summarize_session.md`, `merge_persona.md`, `merge_unified.md`) use markers like `[MASTERED]`, `[PARTIAL: ...]`, `[MISCONCEPTION: ...]`, `[INTRODUCED]`, `[REGRESSION]`, `[ANCHOR: ...]`, `[PERSONA_ERROR: ...]`, `[USER_ERROR: ...]`, etc. All three templates depend on these markers — do not change marker names or format without updating all three.

## Current State

All planned roadmap items are implemented.

**User components (all implemented):**
- TA Office Hours — exercise list → persona picker (one per topic) → per-persona session with AI student persona, read-only code panel, popup mentor
- Pair Coding — exercise list → mode picker (driver/navigator) → per-mode session with AI pair partner, editable code, run button
- Mentor Chat — standalone multi-conversation chat, sidebar with history, auto-title; can create custom user-scoped exercises via tool use
- Custom exercises — mentor can create exercises tailored to a student; appear in student's exercise list with "✦ Custom" badge; new-exercise badge shown on home screen cards

**Manager components (all implemented):**
- Exercise Configuration — create/edit/activate/deactivate exercises per scenario kind; multi-topic entry (separate textarea per topic, `\n---\n` delimiter, Add/Remove/Move controls); persona names auto-assigned from topic list
- User Management — create/delete users, assign roles
- System Configuration — per-persona model selection, max_tokens, allow_registration
- Reporting & Statistics — session/message counts by kind and by user; learning profile viewer; custom exercises report table

**Infrastructure (all implemented):**
- JWT authentication, manager/user roles, manager impersonation of user view
- Learning profile pipeline: summarize session → merge per-persona profile → merge unified profile
- Session archiving (exercise updates, student reset, end session)
- Data export (ZIP) for users and managers
- Claude tool-use loop in `AnthropicClient.complete_with_tools()` (used by mentor standalone for exercise creation)
- Docker-based code execution with pre-warmed container pool — `execution/docker_runner.py`
- Login rate limiting (slowapi, 10/min) + per-username exponential backoff — `rate_limit.py`, `auth/backoff.py`
- WebSocket rate limiting (per-user inter-message floor) + daily per-user spend cap — `ws/rate_limiter.py`, `storage/usage_repository.py`
- JWT revocation via `token_version` with 2h TTL; `POST /auth/logout`
- WebSocket Origin allowlist (CSWSH prevention)
- Prompt injection defence: `<student_profile>` delimited wrapping + LLM screening pass before profile persistence

See `docs/plan.md` for the original design spec.

## Testing Policy

When making code changes to `backend/`:

- **Add a test** when you add a new function, class, or module with testable behavior, or when you add a non-trivial code path.
- **Update existing tests** when you deliberately change the behavior of already-tested code.
- **Do not add a test** when:
  - The change is cosmetic (formatting, comments, renaming without behavior change)
  - The change is silent/structural (internal refactor where external behavior is unchanged)
  - The changed file has no testable logic (config, prompt templates, migrations)

Tests live in `backend/tests/`, named `test_<module>.py`. Follow existing conventions:
- `pytest` + `pytest-asyncio` (`asyncio_mode = "auto"`)
- Descriptive test names: `test_<what>_<outcome>`
- Custom hand-written mocks over `unittest.mock`
- Integration tests preferred (real SQLite, real subprocesses); avoid heavy mocking
- Cover error/negative cases alongside the happy path
- Run with: `cd backend && uv run pytest`

When making code changes to `frontend/`:

- **Add a test** when you add a new hook, utility function, or component with non-trivial logic.
- **Update existing tests** when you deliberately change the behavior of already-tested code.
- **Do not add a test** when:
  - The change is cosmetic (formatting, comments, renaming without behavior change)
  - The changed file is a style/CSS file or type-only declaration
  - The changed file has no testable logic (config, vite.config.ts, index.html)

Tests live alongside source files as `<module>.test.ts(x)`. Shared utilities are in `frontend/src/test/` (setup, MockWebSocket, fixtures). Follow existing conventions:
- Vitest + `@testing-library/react` + `@testing-library/user-event`
- Descriptive test names matching the `describe/it` pattern already in use
- Avoid mocking except where necessary (WebSocket and `convId` in hook tests); integration tests preferred
- Cover error/negative cases alongside the happy path
- Run with: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

## TDD Workflow

When a code change is requested, follow this sequence:

1. **Write tests first.** Before touching implementation code, identify the behavior the change must produce and write one or more tests that assert it. Place tests according to the conventions in *Testing Policy* above.

2. **Confirm tests fail (red).** Run only the new/affected tests and verify they fail with the current code. If a test passes before any implementation change, it is not testing the right thing — revise it.
   - Backend: `cd backend && uv run pytest path/to/test_file.py::test_name`
   - Frontend: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- path/to/file.test.ts`

3. **Implement the change (green).** Make the minimal code change needed to satisfy the tests.

4. **Confirm tests pass.** Re-run the same tests. If they pass, also run the full suite to check for regressions.
   - Backend: `cd backend && uv run pytest`
   - Frontend: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

5. **If tests still fail after implementation**, diagnose before continuing:
   - If the test assertion is wrong or tests the wrong thing, fix the test and restart from step 2.
   - If the implementation is incomplete or flawed, fix the implementation and re-run.
   - If the root cause is unclear after one round of debugging, stop and ask the user for guidance rather than guessing further.

### Timing-dependent and async bugs

When the bug involves a race condition, effect re-firing, or timing-sensitive async behavior, the standard red/green cycle still applies but the test requires extra steps to be deterministic:

- **Control external state explicitly.** Mock `WebSocket.readyState`, fake timers (`vi.useFakeTimers()`), or stub async dependencies so the test does not depend on real I/O timing.
- **Assert intermediate behavior, not just final state.** A race condition that manifests visually often leaves no trace in final rendered state — assert call counts (e.g., how many times `send` was called) or intermediate state transitions instead.
- **If the bug only reproduces end-to-end**, write the unit test to pin the invariant closest to the root cause (e.g., "join is sent exactly once per connection") and add a note that a Playwright integration test may be needed to catch regressions at the UI level.
- **If a test passes before any implementation change**, it is not isolating the race — add explicit synchronization (flush promises, advance timers) or tighten the assertion.

## Commit Conventions

Always commit with `--author="Claude_Bot <claude_bot@anthropic.com>"`. Write a concise subject line (≤72 chars) describing what changed and why. Add a body only when extra context is genuinely needed. Commit explicitly during the session with proper messages — do not rely on the Stop hook to capture work.

## Styling

All pages must follow the design system documented in `docs/style-guide.md`. Key points:

- Pure CSS with CSS custom properties only (no Tailwind)
- All color/typography tokens are in `frontend/src/styles/tokens.css`
- New page CSS files go in `frontend/src/styles/` and must be imported in `index.css`
- Use the component patterns from the style guide (cards, badges, buttons, alerts, modals, tables, sidebar) rather than inventing new ones

## LLM API Conventions

### Prompt caching

All **conversation personas** (`student`, `pair_coder`, `mentor`, `mentor_standalone`) and any future conversation personas **must** pass `cache=True` to `AnthropicClient.complete()` or `complete_with_tools()`. Conversation message lists grow with each turn, making them the primary beneficiaries of caching.

**Pipeline workers** (summarizer, profile_screener) **must not** use `cache=True` — system-prompt caching uses a different API mechanism and the 5-minute TTL is unlikely to yield savings at current usage levels.

If `complete()`/`complete_with_tools()` signatures change, the underlying mechanism (`cache_control={"type": "ephemeral"}` as a top-level argument to `messages.create`) must still be applied for conversation persona calls.

### Structured output

Whenever an LLM call must return a specific format (JSON, schema-constrained), pass the schema via the `output_config` parameter — do **not** rely on prompt instructions alone. `output_config` enforces the format at the Anthropic API level and guarantees correct structure. See `backend/src/mira/personas/pair_coder.py` `RESPONSE_OUTPUT_CONFIG` for a reference example. Docs: https://platform.claude.com/docs/en/build-with-claude/structured-outputs

## Key Conventions

- AI persona configs go in dedicated prompt files (`docs/prompts/`), not inline in code
- Real-time chat and code execution use WebSocket; auth, exercise/user CRUD, stats, and export use HTTP REST
- Code execution uses Docker (`execution/docker_runner.py`) with a pre-warmed container pool
