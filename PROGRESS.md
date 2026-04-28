# AIBiL Learn — Development Progress

## Completed ✅

### Step 1 — Refactor prototype into clean project structure
Done in earlier sessions.

### Step 2 — Auth/login and role-based landing pages
Done in earlier sessions.

### Step 3 — TA Office Hours scenario (exercises table, exercise config UI, delete, manager banner)
Done in earlier sessions.

### Step 4 — Pair Coding scenario 🔄 (just completed)

**Backend**
- DB migration: `mode`, `competence`, `starter_code` columns on `exercises` table
- `Exercise` dataclass updated; all SQL queries extended; `ExerciseRepository` CRUD handles new fields
- Exercise HTTP routes accept/return `mode`, `competence`, `starter_code`
- `docs/prompts/pair_coder_persona.md` prompt template (mode, competence, exercise_description, manager_prompt, starter_code)
- `backend/src/aibil/personas/pair_coder.py` — `build_pair_coder_persona()`, `RESPONSE_SCHEMA_HINT`
- `registry.py` — `"pair-*"` conv_id prefix → `"pair_coder"` kind
- `protocol.py` — `RunCodeRequest` + `CodePayload` added to `ClientMessage` union
- `ws/handler.py` — dispatches `RunCodeRequest` → `chat_service.on_run_code()`
- `chat_service.py`:
  - `on_join` for pair sessions: loads active `pair_coding` exercise, emits `CodeUpdate` with starter code
  - `on_chat_message` for `pair_coder` kind: driver (JSON + code) and navigator (plain text) branches
  - `_handle_pair_reply()`: driver parses JSON and optionally emits `CodeUpdate`; navigator emits plain text
  - `on_run_code()`: runs code via `SubprocessRunner`, emits `TerminalOutput`
  - `_display_content()`: extended to handle `pair_coder` assistant turns

**Frontend**
- `protocol.ts` — `RunCodeRequest`, `CodePayload` types
- `convId.ts` — `getPairConvId()`
- `navigate.ts` — `'pair-coding'` route added
- `App.tsx` — `PairCodingView` case wired
- `EditableCodePanel.tsx` — monospace textarea with language badge, `aria-label="code editor"`
- `PairCodingView.tsx` — full view with `EditableCodePanel`, `TerminalPanel`, `ChatPanel`; combined code+chat send (`[CODE CHANGE]` format); Run button sends `RunCodeRequest`
- `UserHomeView.tsx` — fetches active `pair_coding` exercise; enables/disables Pair Coding card
- `ExerciseConfigView.tsx` — tab bar (TA Office Hours / Pair Coding); Pair Coding form with `mode`, `competence`, `starter_code` fields
- CSS — `.editable-code` in `code.css`; `.tab-bar`, `.tab-btn`, `.exercise-card__meta`, `.run-code-btn` in `exercise-config.css`

**Tests**
- `backend/tests/test_pair_coder_persona.py` — 11 tests
- `backend/tests/test_chat_service_pair.py` — 13 tests
- `frontend/src/components/code/EditableCodePanel.test.tsx` — 6 tests
- `frontend/src/views/PairCodingView.test.tsx` — 6 tests
- Full backend suite: **120 passed**
- Full frontend suite: **199 passed**

### Step 5 — Deactivate Exercise Button ✅

**Backend**
- `POST /exercises/{id}/deactivate` endpoint (manager only); returns updated `ExerciseResponse` with `is_active=false`
- Added `is_active` to `exercise_repository.update()` allowed fields

**Frontend**
- Deactivate button shown on active exercise cards in `ExerciseConfigView.tsx`; hidden for inactive exercises
- `window.confirm` guard before calling `POST /exercises/{id}/deactivate`
- Refreshes exercise list on success

**Tests**
- 5 new backend tests (success, idempotent, 404, 401, 403)
- 5 new frontend tests (button visibility, API call, list refresh, cancel)
- Tightened `/^activate$/i` regex in existing tests so they no longer match "Deactivate"
- Full backend suite: **136 passed**
- Full frontend suite: **205 passed**

### Step 6 — Leave Exercise Button ✅

**Frontend only**
- `TopBar.tsx` — added `onLeave?: () => void` prop; renders `.btn-secondary.leave-btn` "Leave Exercise" button when provided
- `MainView.tsx` + `PairCodingView.tsx` — pass `onLeave={() => navigate('user-home')}` to `TopBar`
- 4 new frontend tests (renders in MainView, renders in PairCodingView, dispatches `aibil:navigate` from each view)
- Full frontend suite: **209 passed**

### Step 7 — Filter CODE CHANGE Messages from Pair Coding Chat Display ✅

**Frontend only**
- `PairCodingView.tsx` — `isCodeChangeMessage` helper; `history_snapshot` handler filters messages starting with `[CODE CHANGE]` before calling `seedFromHistory`
- 4 new frontend tests (no `[CODE CHANGE]` entry on outgoing code send; normal chat message IS shown; `[CODE CHANGE]` filtered from snapshot; non-code-change snapshot messages not filtered)
- Full frontend suite: **213 passed**

### Step 4b — Session Archiving Infrastructure ✅

**Backend**
- DB migrations: `exercise_id`, `archived`, `archive_reason` columns on `sessions` table
- `Session` dataclass updated with new fields and defaults
- `ConversationRepository` protocol extended with `set_session_exercise`, `archive_session`, `get_active_sessions_for_exercise`
- `SqliteRepository`: three new methods; `get_session` and `ensure_session` return fully-populated `Session` objects
- `ChatService.on_join`: records `exercise_id` on the session when an active exercise exists (for both `student` and `pair_coder` kinds)
- `ChatService.on_chat_cleared`: archives the session (`student_reset`) instead of deleting messages; still emits `TerminalClear` + `CodeClear`
- `ChatService.on_archive_session`: new method; archives session and cleans up in-memory state
- `protocol.py`: `ArchiveSession` client message added to `ClientMessage` union
- `ws/handler.py`: dispatches `ArchiveSession` → `chat_service.on_archive_session()`

**Frontend**
- `protocol.ts`: `ArchiveSession` type added to `ClientMessage` union

**Tests**
- 5 new `test_sqlite_repo.py` tests for new repository methods
- 12 new `test_chat_service_archive.py` tests for `on_chat_cleared`, `on_join`, `on_archive_session`
- Full backend suite: **152 passed**
- Full frontend suite: **213 passed**

### Step 5 (renamed) — Exercise-Session Lifecycle and Edit Warning/Reset ✅

**Backend**
- `protocol.py`: `ExerciseReset` server message added to `ServerMessage` union
- `GET /exercises/{id}/session-count` endpoint (manager only) — returns `{ active_count: N }`
- `PUT /exercises/{id}` now archives all active sessions before saving, then calls `notify_exercise_reset` to broadcast `exercise_reset` WS message to affected clients
- `ChatService.notify_exercise_reset()`: broadcasts `ExerciseReset` to all convs with a matching exercise_id
- `server.py`: exposes `conv_repo` and `chat_service` on `app.state` for route dependencies
- 11 new backend tests (`test_exercise_session_lifecycle.py`)
- Full backend suite: **163 passed**

**Frontend**
- `convId.ts`: rewrote localStorage session storage to key by `{exercise_id}_{exercise.updated_at}`; new API: `getOrCreateConvId`, `freshConvId`, `exerciseWasUpdatedSinceLastSession`
- `protocol.ts`: `ExerciseReset` type added to `ServerMessage` union
- `useConvId.ts`: non-popup mode returns `convId: ''` (exercise views manage their own convId)
- `MainView.tsx`: fetches active exercise on mount; shows loading/no-exercise states; update banner (dismissible) when exercise changed since last session; handles `exercise_reset` WS message with reset modal and "Start New Session" flow
- `PairCodingView.tsx`: same pattern as MainView for `pair_coding` kind
- `ExerciseConfigView.tsx`: session-count check before saving an edit; shows warning modal with count and "Save and Reset Sessions" / "Cancel" buttons
- 22 new frontend tests across MainView, PairCodingView, ExerciseConfigView
- Full frontend suite: **235 passed**

### Step 6 — "Start Again" for Pair Coding and Archive-Based "Clear Chat" for TA ✅

**Frontend only**
- `PairCodingView.tsx` — `handleStartAgain`: confirmation dialog → `archive_session` → `freshConvId` → clear local state → `join`; "Start Again" button (`.btn-secondary.start-again-btn`) in TopBar; TODO comment for step-7 summarization hook
- `MainView.tsx` — `handleClearChat` rewritten as async archive-and-fresh-session flow: `archive_session` → `fetchActiveExercise` → `freshConvId` → clear local state → `join`; confirmation text updated; same TODO comment
- 9 new frontend tests across PairCodingView (7) and MainView (3): archive_session sent, join sent with new conv_id, chat/code/terminal cleared, cancel is a no-op
- Added top-level `afterEach` + `beforeEach` to PairCodingView.test.tsx to re-stub `fetch` after `vi.unstubAllGlobals()` calls
- Full frontend suite: **244 passed**
- Full backend suite: **163 passed** (no backend changes)

### Step 7 — Manager Control of Student Reset ✅

**Backend**
- DB migration: `allow_student_reset INTEGER DEFAULT 1` column on `exercises` table
- `Exercise` dataclass updated with `allow_student_reset: bool = True`
- All SQL queries (`get`, `list_by_kind`, `get_active`, `create`, `update`) extended to read/write the new column
- `ExerciseResponse` Pydantic model includes `allow_student_reset`
- `CreateExerciseRequest` includes `allow_student_reset: bool = True`
- `UpdateExerciseRequest` includes `allow_student_reset: bool | None = None` (optional, no-break for existing clients)
- `create_exercise` handler passes `allow_student_reset` to `repo.create()`
- 9 new backend tests in `test_allow_student_reset.py`
- Full backend suite: **172 passed**

**Frontend**
- `Exercise` type in `MainView.tsx`, `PairCodingView.tsx`, and `ExerciseConfigView.tsx` updated with `allow_student_reset: boolean`
- `MainView.tsx` — "Clear Chat" button: `disabled` when `allow_student_reset === false`; `title` tooltip set to manager message when disabled
- `PairCodingView.tsx` — "Start Again" button: same pattern
- `ExerciseConfigView.tsx` — `allow_student_reset` added to both form state types and empty defaults; "Allow students to reset their session" checkbox in TA Office Hours and Pair Coding create/edit forms; `openEdit` pre-populates checkbox; `doSave` includes field in POST/PUT body
- 13 new frontend tests across MainView, PairCodingView, ExerciseConfigView
- Full frontend suite: **257 passed**

### Step 8 — User Management (Create, List, Delete) ✅

**Backend**
- `UserRecord` dataclass (`username`, `role`, `created_at`) in `auth/repository.py`
- Three new `UserRepository` methods: `list_all_users()`, `get_user_record()`, `delete_user()`
- New `backend/src/aibil/auth/user_routes.py` router (prefix `/users`):
  - `GET /users` — list all users (no passwords), manager only
  - `POST /users` — create user with Pydantic validation (username ≥ 3 chars, alphanumeric+underscore; password ≥ 8 chars; role must be `"user"` or `"manager"`); returns 201; 409 on duplicate
  - `DELETE /users/{username}` — delete user; 204 on success; 404 if not found; 400 if deleting own account
- Router registered in `server.py`
- 21 new backend tests in `test_user_management.py` (all endpoints, all error paths, auth/role checks)
- Full backend suite: **193 passed**

**Frontend**
- `UserManagementView.tsx` — user list table (Username, Role, Created, Actions) with Delete button and confirmation dialog; Create Account form with client-side validation, inline error on 409, form cleared on success
- `frontend/src/styles/user-management.css` — view layout, table styles, form styles, role badge variants
- `navigate.ts` — `'user-management'` added to `AppRoute`
- `App.tsx` — `user-management` case wired to `UserManagementView`
- `ManagerHomeView.tsx` — "System Configuration" coming-soon card replaced with live "User Management" card
- 13 new frontend tests in `UserManagementView.test.tsx`
- Full frontend suite: **270 passed**

### Step 9 — Settings Page and Change Password ✅

**Backend**
- `POST /auth/change-password` endpoint (any authenticated user); validates current password (400 if wrong), enforces new password ≥ 8 chars (422), hashes and stores new password, returns 200 `{ message: "Password changed successfully" }`
- `UserRepository.update_password()` method added
- `ChangePasswordRequest` Pydantic model with `@field_validator` for min-length
- 7 new backend tests in `test_change_password.py` — all pass
- Full backend suite: **200 passed**

**Frontend**
- `navigate.ts` — `'settings'` added to `AppRoute`
- `App.tsx` — `settings` case wired to `SettingsView`
- `SettingsView.tsx` — two-panel layout (sidebar + main); "Account" category with Change Password form; client-side validation (length, match); success/error feedback; role-aware back navigation (user-home or manager-home)
- `frontend/src/styles/settings.css` — settings layout styles using CSS custom properties
- `frontend/src/styles/index.css` — imports `settings.css`
- `UserHomeView.tsx` — Settings card added
- `ManagerHomeView.tsx` — Settings card added
- 11 new `SettingsView.test.tsx` tests + 2 new `UserHomeView.test.tsx` tests + 3 new `ManagerHomeView.test.tsx` tests
- Full frontend suite: **285 passed**

### Step 5 (Roadmap) — Supervisor Standalone Chat ✅

**Backend**
- DB migration: `conversation_title TEXT` column on `sessions` table
- `ConversationMeta` dataclass added to `storage/base.py`
- `ConversationRepository` protocol extended: `list_conversations`, `set_conversation_title`, `update_conversation_title`
- `SqliteRepository` implements all three; `list_conversations` LEFT JOINs messages for `last_message_at`, orders by it DESC
- `registry.py`: `"supervisor-standalone-*"` prefix → kind `"supervisor_standalone"` (checked before `"supervisor"`)
- `supervisor.py`: `build_supervisor_standalone_persona()` with new `supervisor_standalone_persona.md` prompt template (learning profile placeholder, no transcript)
- `build_default_registry()` registers `supervisor_standalone`
- `chat_service.py`:
  - `supervisor_standalone` branch in `on_chat_message`: renders system prompt without transcript, broadcasts reply
  - Auto-title: after first exchange (2 messages), fires `asyncio.create_task(_generate_auto_title)` which calls LLM with a short summarize prompt and stores result via `set_conversation_title`
- `backend/src/aibil/conversations/routes.py` (new router, prefix `/conversations`):
  - `GET /conversations?kind=supervisor_standalone` — returns `[ConversationMetaResponse]` for the authenticated user, sorted by `last_message_at` DESC
  - `PATCH /conversations/{conv_id}` — updates title; 403 if wrong owner, 404 if not found
- Router registered in `server.py`

**Frontend**
- `convId.ts`: `getSupervisorStandaloneConvId(index)` and `freshSupervisorStandaloneConvId(index)` using `aibil:supervisor_standalone:{index}:conv_id` localStorage keys
- `navigate.ts`: `'supervisor-standalone'` added to `AppRoute`
- `ConversationSidebar.tsx`: sidebar component with conv list, "New conversation" button, active highlighting, inline rename on title click
- `SupervisorStandaloneView.tsx`: two-panel layout; fetches conversation list on mount; auto-selects first or creates new; re-joins on conv switch; delegates rename to `PATCH /conversations/{conv_id}`
- `App.tsx`: `supervisor-standalone` case wired to `SupervisorStandaloneView`
- `UserHomeView.tsx`: Supervisor Chat card now active (navigates to `supervisor-standalone`)
- `supervisor-standalone.css`: sidebar and view styles; imported in `index.css`

**Tests**
- `backend/tests/test_conversation_list.py` — list endpoint, PATCH title, auth/ownership checks, `kind_for_conv_id` correctness
- `backend/tests/test_auto_title.py` — auto-title fires after first exchange, not on second, uses short prompt
- `frontend/src/components/supervisor/ConversationSidebar.test.tsx` — 9 tests
- `frontend/src/views/SupervisorStandaloneView.test.tsx` — 6 tests
- Full backend suite: **215 passed**
- Full frontend suite: **303 passed**

### Step 5 UAT Bug Fixes ✅

Three bugs found in UAT of the Supervisor Standalone Chat feature were fixed following TDD.

**Bug 1 — Missing `/conversations` proxy rule (Critical)**
- `frontend/vite.config.ts`: added `/conversations` to proxy block so `GET /conversations*` and `PATCH /conversations/*` reach the backend in dev. No new test (config file has no testable logic).

**Bug 2 — `_generate_auto_title` stores empty string (High)**
- `backend/src/aibil/orchestration/chat_service.py`: added `if stripped:` guard before `set_conversation_title`; logs warning on blank LLM response
- 2 new tests in `backend/tests/test_auto_title.py` (`test_auto_title_does_not_store_empty_string`, `test_auto_title_does_not_store_whitespace_only`)
- Full backend suite: **217 passed**

**Bug 3 — Disconnect banner duplicates on every retry (Low)**
- `frontend/src/hooks/useChatHistory.ts`: new `appendUniqueSystem(stableId, text)` method (upsert by stable id)
- `frontend/src/views/SupervisorStandaloneView.tsx`: replaced flag approach with `appendUniqueSystem('disconnect-banner', …)` + `prevStatus` ref so the upsert only fires on the *transition* into `'disconnected'`, preventing an infinite render loop
- `frontend/src/views/SupervisorStandaloneView.test.tsx`: controllable `mockWsState` + 1 new test asserting exactly one banner across two disconnect cycles
- Full frontend suite: **307 passed**

See `docs/change_tracking/step5/fix_summary.md` for full details.

### Step 6 (Roadmap) — Manager Interfaces ✅

**Backend**
- `system_config` table in `schema.sql`; seeded with defaults on every `connect()` via `INSERT OR IGNORE`
- `ConfigRepository` (`storage/config_repository.py`): `get`, `set`, `list_all`; `CONFIG_DEFAULTS` dict for seeding
- `manager/config_routes.py` — `GET /manager/config`, `PATCH /manager/config` (manager only)
- `manager/stats_routes.py` — `GET /manager/stats/summary` (per-kind session/message counts + per-user rollup), `GET /manager/stats/user/{id}` (session detail with message counts)
- `manager/user_routes.py` — `GET /manager/users` (with integer `id`), `PATCH /manager/users/{id}` (role update, blocks self-demotion)
- `AnthropicClient.complete`: optional `model` and `max_tokens` kwargs override instance defaults per call
- `ChatService`: `config_repo` parameter; `_model_for(key)` and `_max_tokens()` helpers; all LLM calls (`student`, `pair_coder`, `supervisor`, `supervisor_standalone`) pass config-driven model and max_tokens overrides
- All three manager routers + `ConfigRepository` registered in `server.py`
- 8 new tests in `test_config_repository.py`; 8 new tests in `test_stats_routes.py`
- Full backend suite: **233 passed**

**Frontend**
- `SystemConfigView.tsx` — model dropdowns (haiku/sonnet/opus), `max_tokens` numeric input, `allow_registration` checkbox; user table with Promote/Demote buttons calling `PATCH /manager/users/{id}`
- `ReportingView.tsx` — per-kind summary table; per-user table; click a row to expand inline session detail (conv_id, kind, created, message count)
- `UserHomeView.tsx` — reads `sessionStorage['aibil:impersonating']`; shows warning banner with "Return to manager view" button that clears the flag and navigates back
- `ManagerHomeView.tsx` — "View as User" sets the impersonation flag before navigating; Reporting and System Configuration cards now active (removed Coming Soon stub)
- `navigate.ts` / `App.tsx` — `system-config` and `reporting` routes wired
- `system-config.css`, `reporting.css` (includes `.impersonation-banner`); imported in `index.css`
- 7 new `SystemConfigView.test.tsx` tests; 5 new `ReportingView.test.tsx` tests; 4 new impersonation tests in `UserHomeView.test.tsx`
- Full frontend suite: **323 passed**

### Step 7a — Summarization Core & Storage ✅

**Prompt templates**
- `docs/prompts/merge_persona.md` — replaced `{prior_session_id}` / `{new_session_id}` in instruction body with `<angle-bracket>` notation so `PromptLoader.render()` doesn't try to substitute them
- `docs/prompts/merge_unified.md` — same fix for all instruction-body `{...}` expressions; collapsed the multi-persona data section into a single `{persona_profiles}` placeholder built dynamically by `Summarizer`

**Database**
- Two new tables in `backend/src/aibil/storage/schema.sql`:
  - `learning_profiles (user_id, persona_name) PRIMARY KEY` — stores per-persona and unified profiles
  - `session_summaries` — permanent record of every raw session summary; FK to `sessions`
  - Index on `(user_id, persona_name)` for fast profile lookups

**Backend — storage**
- `backend/src/aibil/storage/profile_repository.py` — `ProfileRepository` with:
  - `get_profile`, `upsert_profile` — read/write learning profiles
  - `save_session_summary` — persist raw session summaries
  - `get_all_persona_profiles` — returns all non-unified profiles for a user
  - `count_persona_sessions`, `get_earliest_session_id` — used by pipeline for session ID generation and merge context

**Backend — summarization**
- `backend/src/aibil/summarization/__init__.py` + `summarizer.py` — `Summarizer` class:
  - `summarize_session(messages, persona_name, session_id)` — renders `summarize_session.md`, calls LLM
  - `merge_persona_profile(...)` — renders `merge_persona.md`, merges new summary into per-persona profile
  - `merge_unified_profile(persona_profiles)` — builds profiles block, renders `merge_unified.md`, rebuilds unified profile
  - `run_pipeline(conv_id, user_id, persona_name, messages)` — orchestrates all three steps; first session skips persona merge

**Tests**
- `backend/tests/test_summarization.py` — 20 tests:
  - 9 `ProfileRepository` integration tests (real SQLite)
  - 11 `Summarizer` pipeline tests with `MockLLM` returning controlled marker-heavy strings
  - Verifies `upsert_profile` receives expected merged content; call counts for first vs. second sessions; system prompts contain expected marker docs
- Full backend suite: **253 passed** (no regressions)

### Step 7b — Pipeline Integration & Injection ✅

**Protocol**
- `backend/src/aibil/ws/protocol.py` — `EndSession` Pydantic model added to `ClientMessage` union (`{ type: "end_session", conv_id }`)
- `frontend/src/lib/protocol.ts` — `EndSession` type added to `ClientMessage` union

**Backend — `ChatService`**
- `profile_repo: ProfileRepository | None = None` parameter added to `__init__`; stored as `self._profile_repo`
- `self._unified_profiles: dict[str, str] = {}` initialized alongside `_code_state`
- `on_join`: for `supervisor`/`supervisor_standalone` kinds, fetches unified profile via `profile_repo.get_profile(user_id, "unified")` and stores in `_unified_profiles[conv_id]`
- `on_chat_message`: for both supervisor kinds, prepends `[CONVERSATION MEMORY]` block to system prompt if a profile was stored at join time
- `maybe_run_pipeline(conv_id, user_id, summarizer)` — checks kind (only `student`/`pair_coder`), counts user messages (≥ 3 required), resolves `persona_name`, then calls `summarizer.run_pipeline`

**Backend — `WSHandler`**
- Imports `EndSession` and `asyncio`
- New `EndSession` dispatch branch: retrieves `ws.app.state.summarizer`, fires `asyncio.create_task(self._chat.maybe_run_pipeline(...))` — non-blocking

**Backend — `routes.py`**
- `finally` block: after unregistering connections, iterates `joined` and fires `asyncio.create_task(handler._chat.maybe_run_pipeline(conv_id, user.username, summarizer))` for each session, using `ws.app.state.summarizer`

**Backend — `server.py`**
- `ProfileRepository(repo._conn)` instantiated and stored as `app.state.profile_repo`
- `AnthropicClient` extracted to local `llm` variable; `Summarizer(llm=llm, profile_repo=profile_repo, prompts_dir=settings.prompts_dir)` stored as `app.state.summarizer`
- `profile_repo` passed into `ChatService(...)`

**Tests**
- `backend/tests/test_pipeline_trigger.py` — 3 tests:
  - `EndSession` dispatch uses `asyncio.create_task` (non-blocking)
  - `maybe_run_pipeline` skips sessions with fewer than 3 user messages
  - Disconnect before joining (empty `joined`) never calls `maybe_run_pipeline`
- `backend/tests/test_chat_service_supervisor.py` — 2 tests:
  - `on_join` stores unified profile; `on_chat_message` injects `[CONVERSATION MEMORY]` block into supervisor system prompt
  - No injection when no unified profile exists for the user
- Full backend suite: **258 passed** (no regressions)
- Pre-existing frontend test failure in `SupervisorStandaloneView` (unrelated to this step) confirmed pre-existing

### Step 7c — Frontend Controls & Manager Visibility ✅

**Frontend**
- `MainView.tsx` — "End Session" button (`.btn-danger`) in `TopBar`; sends `end_session` WS message and navigates to `user-home`
- `PairCodingView.tsx` — same "End Session" button added alongside "Start Again" and "Run"
- `ReportingView.tsx` — tab strip added to inline user detail row: **Sessions** (existing table, unchanged) and **Learning Profile** (lazy-fetches `GET /manager/users/{user_id}/profile`, displays `<pre className="profile-text">`, shows "No profile yet." when null)
- `reporting.css` — `.detail-tabs`, `.detail-tab`, `.detail-tab--active`, `.profile-text` styles added (using `--font-code`, `--surface2`, `--accent`, `--border`, `--radius` tokens)

**Backend**
- `manager/user_routes.py` — `ProfileResponse` model + `GET /manager/users/{user_id}/profile` endpoint (manager only); calls `profile_repo.get_profile(user_id, "unified")`; always returns HTTP 200 with `{ profile_text: str | null }`

**Tests**
- 2 new `MainView.test.tsx` tests — End Session sends `end_session`, navigates to `user-home`
- 2 new `PairCodingView.test.tsx` tests — same
- `backend/tests/test_manager_routes.py` (new) — 3 tests: null when absent, text when present, 403 for non-manager
- Full backend suite: **261 passed** (no regressions)
- Full frontend suite: **329 passed** (no regressions)

### Multi-Exercise Selection with Per-Topic Personas ✅

Students now navigate through an exercise list before reaching the chat, enabling multiple exercises to be active simultaneously.

**Navigation flow:**
```
UserHomeView → ExerciseListView → PersonaSelectView → MainView (TA)
UserHomeView → ExerciseListView → ModeSelectView   → PairCodingView (Pair)
```

**Backend**
- DB migration: `persona_names TEXT` column on `exercises` table
- `Exercise` dataclass + all SELECT queries include `persona_names`
- `ExerciseRepository.activate(exercise_id)` — only activates target, does NOT deactivate others
- `ExerciseRepository.list_active_by_kind(kind)` — returns all active exercises for a kind
- `ExerciseResponse` includes `persona_names`; auto-assigned from 26-name pool when topics are created/updated
- `GET /exercises/active-list?kind=` endpoint (student auth) returns all active exercises
- `JoinMessage` gains `exercise_id`, `topic_index`, `mode` fields
- `student.format_topics(exercise, topic_index)` — returns a single topic when `topic_index` is given
- `ChatService.on_join` reads `exercise_id`, `topic_index`, `mode` from join message; stores in per-session dicts
- `ChatService.on_chat_message` passes `topic_index` to `format_topics` for student persona

**Frontend**
- `navigate(route, state?)` now carries route state; App.tsx parses and routes it
- `convId.ts`: `getOrCreateConvIdForPersona` / `freshConvIdForPersona` (key: exerciseId × topicIndex); `getOrCreateConvIdForPair` / `freshConvIdForPair` (key: exerciseId × mode)
- `ExerciseListView`: fetches `GET /exercises/active-list` and shows cards; empty state message
- `PersonaSelectView`: splits topics/persona_names by newline into one card per topic with name
- `ModeSelectView`: Driver and Navigator cards
- `UserHomeView`: TA and Pair cards always active, navigate directly to `exercise-list`
- `MainView` / `PairCodingView`: accept optional `routeState` prop; use provided convId directly (no fetch); include `exercise_id` / `topic_index` / `mode` in join message
- `ExerciseConfigView`: shows assigned persona names for TA exercises; `persona_names` field in Exercise type
- `protocol.ts`: `exercise_id`, `topic_index`, `mode` added to `JoinMessage`

**Tests**
- 8 new backend tests: `list_active_by_kind`, `activate` (non-deactivating), `persona_names` persistence
- ~12 new exercise routes tests: `/active-list`, persona name assignment, activate second keeps first active
- 8 new `test_student_persona.py` tests: `format_topics` with/without `topic_index`
- 10 new `test_chat_service_exercise_join.py` tests: exercise routing, topic_index usage
- New frontend views fully tested (ExerciseListView, PersonaSelectView, ModeSelectView)
- Updated UserHomeView tests: always-active cards, exercise-list navigation
- New MainView routeState tests (4): convId from state, exercise_id/topic_index in join, allow_student_reset
- New PairCodingView routeState tests (3): convId from state, exercise_id/mode in join
- Full backend suite: **319 passed**
- Full frontend suite: **381 passed**

### Bug fixes: per-topic persona isolation and manager topic-entry UX ✅

Three bugs in the multi-exercise / per-topic persona feature were fixed following TDD.

**Bug 1 — Auto-greeting ignores topic_index (Backend)**
- `chat_service._send_auto_greeting` was calling `format_topics(exercise)` without passing `topic_index`, so the AI's very first greeting used all topics instead of the one assigned to the selected persona.
- Fix: read `self._session_topic_index.get(conv_id)` and pass it to `format_topics`.
- 1 new test: `test_auto_greeting_uses_topic_index_in_system_prompt`

**Bug 2 — Persona cards showed raw topic text instead of exercise description (Frontend)**
- `PersonaSelectView` displayed the verbatim topic string on each card.
- Fix: render `exercise.description` instead (hidden if null).
- 2 updated tests: `shows the exercise description on each persona card`, `does not show raw topic text on persona cards`

**Bug 3 — Topic delimiter restricts multi-paragraph topic descriptions (Backend + Frontend)**
- Topics were newline-separated, preventing managers from writing multi-line topic descriptions.
- Fix: switch to `\n---\n` as the topic separator throughout (backend `format_topics`, `_assign_persona_names`; frontend `PersonaSelectView` split; `ExerciseConfigView` load/save).
- Manager exercise form now shows separate textarea per topic with Add Topic / Remove / Move Up / Move Down controls instead of a single textarea.
- Tests updated to use the new delimiter throughout; new tests cover multi-paragraph topics, blank-topic filtering, multi-field UI interactions, and round-trip save.
- Full backend suite: **321 passed**
- Full frontend suite: **387 passed**

### Supervisor-Created Custom Exercises ✅

Students can now ask the standalone supervisor to create custom exercises tailored to their individual learning gaps. The supervisor AI calls a `create_exercise` tool, the exercise is stored user-scoped in the database, and it appears in the student's exercise list with a "✦ Custom" badge. Managers see a reporting table of all custom exercises created across users.

**Backend**
- DB migration: `created_by_user_id TEXT` and `target_user_id TEXT` columns on `exercises`
- `Exercise` dataclass updated with the two new fields; `CustomExerciseRecord` dataclass for manager report
- `ExerciseRepository.create_user_exercise()` — inserts a user-scoped exercise (always active; no global single-active constraint)
- `ExerciseRepository.list_active_by_kind(kind, user_id=None)` — now accepts `user_id`; returns global active exercises UNION user-scoped exercises for that user
- `ExerciseRepository.list_all_custom_exercises()` — returns all user-scoped exercises with an `interacted` bool (JOIN on sessions)
- `ExerciseRepository.set_active()` — only deactivates global (manager-created) exercises, never user-scoped ones
- `AnthropicClient.complete_with_tools(*, system, messages, tools, tool_executor, ...)` — new method implementing the standard Claude tool-use loop (calls API → executes tools → repeats until text response)
- `protocol.py` — `ExerciseCreated` server→client message type added
- `ChatService`: `_session_user_id` dict to cache user_id per supervisor_standalone session; `CREATE_EXERCISE_TOOL` constant; `supervisor_standalone` branch in `on_chat_message` replaced `complete()` with `complete_with_tools()` + `_exercise_tool_executor` that creates the exercise, broadcasts `ExerciseCreated`, and returns a tool result string
- `GET /exercises/active-list` — now extracts `user_id` from JWT and passes it to `list_active_by_kind`
- `ExerciseResponse` — includes `created_by_user_id` and `target_user_id` fields
- `GET /exercises/custom-report` — new manager-only endpoint returning `CustomExerciseReportItem` list (date, kind, mode, user, interacted, details)
- `docs/prompts/supervisor_standalone_persona.md` — added `## Creating custom exercises` section documenting the tool, when to use it, and exercise types

**Frontend**
- `protocol.ts` — `ExerciseCreated` type added to `ServerMessage` union
- `SupervisorStandaloneView.tsx` — handles `exercise_created` message: increments `aibil:new_exercise_badge` in localStorage, appends a system message with the exercise title
- `UserHomeView.tsx` — reads badge count from localStorage on mount; renders a red count badge on both exercise navigation cards when count > 0
- `ExerciseListView.tsx` — clears `aibil:new_exercise_badge` on mount; renders `✦ Custom` badge on cards where `created_by_user_id` is set
- `ReportingView.tsx` — "Custom Exercises" table section (Date, Type, Mode, User, Interacted, Details) above the by-user table; fetches `GET /exercises/custom-report`
- `exercise-list.css` — `.card__title-row`, `.exercise-badge--custom`, `.exercise-badge--new` styles

**Tests**
- 8 new backend tests: `test_exercise_repository.py` (create_user_exercise, list_active_by_kind user-scoped filtering, list_all_custom_exercises)
- 3 new `test_anthropic_client.py` tests: complete_with_tools loop, no-tool path, tool_result pass-through
- 2 new `test_chat_service_supervisor.py` tests: tool creates exercise + broadcasts ExerciseCreated; graceful error handling
- Updated `test_auto_title.py` (6 tests): mock `complete_with_tools` for chat reply, `complete` for auto-title
- 3 new `ExerciseListView.test.tsx` tests: custom badge, no badge for global exercises, clears localStorage badge
- 2 new `UserHomeView.test.tsx` tests: badge shown when localStorage count > 0, absent when 0
- Full backend suite: **335 passed**
- Full frontend suite: **394 passed**

### Fix: Persona Names on Supervisor-Created Custom Exercises ✅

Custom exercises created by the supervisor tool were stored with `persona_names = NULL`, causing `PersonaSelectView` to display "Student 1" instead of a real name.

**Root cause:** `create_user_exercise` did not derive `persona_names` from `topics` the way the manager exercise-creation route did.

**Fix:**
- Extracted name-assignment logic from `exercise/routes.py` into a new shared `exercise/utils.py` (`assign_persona_names`)
- `routes.py` now imports `assign_persona_names` from `exercise/utils.py`
- `storage/exercise_repository.py` imports `assign_persona_names` and calls it inside `create_user_exercise` when `persona_names` is not explicitly provided

**Tests:** 3 new `test_exercise_repository.py` tests covering multi-topic, single-topic, and no-topics cases.
- Full backend suite: **344 passed**

### Remove ModeSelectView; add mode badge to pair coding exercise cards ✅

Students no longer see a Driver/Navigator choice screen — the mode is pre-configured by the manager on the exercise. Clicking a pair coding exercise now goes straight to `PairCodingView`. Exercise cards show a "you code" badge (driver) or "you guide" badge (navigator).

**Frontend**
- `ExerciseListView.tsx` — for pair coding exercises: navigate directly to `pair-coding` using `getOrCreateConvIdForPair` with the exercise's own `mode`; render `exercise-badge--mode` span ("you code" / "you guide") when `mode` is set
- `navigate.ts` — removed `'mode-select'` from `AppRoute`
- `App.tsx` — removed `ModeSelectView` import and `mode-select` route case
- `exercise-list.css` — added `.exercise-badge--mode` style
- Deleted `ModeSelectView.tsx`, `ModeSelectView.test.tsx`, `mode-select.css`
- `index.css` — removed `mode-select.css` import
- Updated `ExerciseListView.test.tsx`: replaced mode-select navigation test; added badge tests (driver, navigator, null)
- Full frontend suite: **395 passed**

## Current Task 🔄
(none)

## Next Tasks 📋

- See `docs/open_questions.md` for unresolved design decisions
- Docker-based code execution (currently subprocess)
