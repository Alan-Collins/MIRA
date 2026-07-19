# Progress

## ✅ Predict-run test-run diagnostic mounts saved exercise data files (2026-07-19)

The snippet "test run" ran with no data files, so it would quietly fail for any exercise whose
snippet reads an uploaded file — despite predict-run supporting data files. Fixed by mounting them.

- **Backend.** `PredictRunSnippetDebugBody` gains optional `exercise_id`; when present,
  `debug_predict_run_snippet` loads the exercise (404 if missing) and routes through
  `build_run_kwargs(exercise, file_store)` — the same helper the real run + hidden-tests diagnostic
  use — so uploaded data files and resource overrides are mounted. The editor's per-snippet
  `before_script` still overrides any stored/exercise-level value.
- **Frontend.** `runSnippetDebug` sends `exercise_id: editingId` only when editing a saved exercise
  (omitted while creating, where no files exist yet).

TDD: added backend tests for data-file mounting, editor-`before_script`-wins, and unknown-id 404;
frontend test asserts create-mode omits `exercise_id`. Backend `test_exercise_routes.py` +
`test_predict_run_exercise.py` 95 green; frontend `ExerciseConfigView.test.tsx` 63 green.

## ✅ Per-snippet "test run" diagnostic for Predict & Run (2026-07-19)

Gave predict-run authors a way to confirm a snippet + its setup script behave as expected before
saving — the affordance pair/broken-code already had via "Run hidden tests".

- **Backend.** New manager-only ad-hoc endpoint `POST /exercises/debug/predict-run-snippet`
  (`exercise/routes.py`): runs a single snippet against its own `before_script` in the sandbox
  (mirroring `_handle_predict_run_run`'s setup→snippet path) with no saved exercise required, so it
  works on the editor's unsaved text. Returns `exit_code`/`stdout`/`stderr`/`language` plus a
  `setup_failed` flag (via `is_setup_failure`), with the internal `SETUP_FAILED_MARKER` stripped
  from surfaced output. Validates blank code (422) and language (400).
- **Frontend.** Per-snippet "Test run this snippet" button + raw-output `<dl>` under each snippet in
  the predict-run form (`ExerciseConfigView.tsx`), reusing the `.hidden-tests-debug`/`.debug-details`
  styles. Run state (`snippetRunningIdx`/`snippetResults`/`snippetErrors`) is keyed by snippet index;
  a failed setup script is called out distinctly from a failed snippet.

TDD: 7 backend endpoint tests (output/forwarding/setup-failure/validation/authz) + a frontend test
asserting the editor's snippet+setup are forwarded and output rendered (red → green). Backend
`test_exercise_routes.py` 82 green; frontend `ExerciseConfigView.test.tsx` 63 green.

## ✅ Per-snippet sandbox setup script for Predict & Run (2026-07-19)

Predict-run authors can now contrive the environment each snippet is interpreted against. Each
prediction item carries its own optional `before_script`, run with `sh` inside the sandbox
immediately before *that* snippet's code and independent of every other snippet (unlike the single
exercise-level `before_script` used by pair/broken-code).

- **Backend model.** Added `before_script: str | None` (max 32000) to `PredictionItem`
  (`exercise/routes.py`); `_prediction_items_to_storage` persists it only when non-empty and
  `_prediction_items_from_exercise` reads it back, so it round-trips through
  `prediction_items_json` and the manager list/read responses.
- **Execution.** `_handle_predict_run_run` (`chat_service.py`) now overrides the run kwargs'
  `before_script` with the current item's own value (popping it when the item has none), so each
  snippet runs against its own setup rather than any exercise-level default.
- **Coach context.** `_format_prediction_items` appends the setup script to the persona system
  prompt (never shown to the student) so reconciliation reflects the contrived environment.
- **Frontend.** New per-snippet "Sandbox setup script (optional)" `CodeField` (bash) in the
  predict-run form; `PredictionItemDraft`/`makePredictionItem`, the load-from-exercise,
  load-from-draft, and save-payload mappings all carry `before_script` (saved as `null` when blank).

TDD: added backend round-trip + per-item run-forwarding tests and a frontend save test (red →
green). Shared `FakeRunner` now records run kwargs. Affected suites green; 3 pre-existing
unrelated failures (CLI/LTI/indexing `FakeLLM.current_model`) untouched.

## ✅ Fix predict-run language ignoring the module/section copy-down default (2026-07-19)

New "Predict & Run" exercises always started as Python regardless of the parent module/section
language. Root cause: the copy-down effect in `ExerciseConfigView` only wrote
`pairForm.starter_code_language`, but predict_run stores language *per snippet*
(`predictionItems[].language`), seeded via `makePredictionItem()` (hardcoded `'python'`) in both the
initial state and `openCreate`. Only the "Add Snippet" button already used `resolvedDefaultLanguage`,
so the *first* snippet was always Python. (pair_coding / broken_code were unaffected — they read the
pairForm value the effect maintained.)

- Extended the copy-down `useEffect` to also map `resolvedDefaultLanguage` onto every prediction
  snippet while `editingId === null && !langOverridden` (identity-preserving when already matching).
- The per-snippet Language `<select>` now sets `langOverridden` on change, mirroring the pairForm
  select, so a manual snippet-language choice stops copy-down.

TDD: added a predict-run copy-down test in `ExerciseConfigView.test.tsx` (red → green). Full frontend
suite green (1343).

## ✅ Re-scope OpenAI providers: Responses = real OpenAI, Chat Completions = local-only (2026-07-19)

Split the two OpenAI built-ins by audience so each has one clear, working job. Background: the
Chat Completions provider needed `reasoning_effort="none"` to send tools, but gpt-5.6-terra
*rejects* tools with that setting — a dead end for real OpenAI. The Responses provider was added to
serve real OpenAI; Chat Completions is now scoped to self-hosted / OpenAI-compatible local servers
(Ollama/vLLM/LiteLLM).

- **`providers/openai.py` (Chat Completions) → local-only.** Display name "OpenAI-compatible
  (local / self-hosted)"; `is_configured()` gates on `LOCAL_LLM_BASE_URL` (not a key);
  `create()` reads `LOCAL_LLM_BASE_URL` / `LOCAL_LLM_MODEL` / optional `LOCAL_LLM_API_KEY`
  (defaults to a placeholder). Dropped the `reasoning_effort="none"` tool hack entirely and the
  hardcoded gpt-5.6 tier map (empty `MODEL_TIERS` → all tiers fall back to `default_model`).
- **`providers/openai_responses.py` → owns the "OpenAI" name.** Display name changed to "OpenAI"
  (it's the one that actually works against real OpenAI). Given its own explicit gpt-5.6 tier map
  (`luna`/`terra`/`sol`) since it no longer shares `OpenAIProvider`'s (now-empty) map; removed the
  now-unused import.
- Decision: kept Chat Completions as a built-in (not demoted to a plugin skeleton) — it's working
  translation code for a universal wire format; `_example_provider.py` remains the template for
  *non*-OpenAI-compatible APIs. Did **not** add local variants for the Anthropic/Responses shapes
  (Chat Completions already reaches every local server; Anthropic-compat + cache_control is risky).
- Docs: rewrote the provider docstring, README "Do you even need a plugin?" box, `backend/CLAUDE.md`
  provider paragraph, and `.env.example`; added the note that the Responses provider also honors
  `OPENAI_BASE_URL` for a proxy implementing `/v1/responses`.

TDD: inverted the reasoning-effort tests, re-based config tests on `LOCAL_LLM_*`, added a
Responses-named-"OpenAI" routes test. `test_openai_provider` + `test_openai_responses_provider` +
`test_llm_provider_routes` all green (89). Full suite: same 3 pre-existing failures + 1 order-flaky
LTI error as before, all unrelated (confirmed on clean tree via stash).

## ✅ Summarizer gate: total-conversation floor + per-exercise-type thresholds (2026-07-19)

Reworked the min-turns gate in `ChatService.maybe_run_pipeline`
(`backend/src/mira/orchestration/chat_service.py`) so short-but-meaningful sessions aren't dropped
from learning-evidence extraction. Four changes:

1. **Threshold counts the whole conversation, not the delta since the watermark.** Previously the
   floor counted only user turns newer than `last_summarized_message_id`, so a mature session
   summarised at 10 turns that got 2 trailing turns (the highest-signal, post-preamble ones) fell
   under the floor and was silently settled. The "is there anything new at all?" concern is already
   the separate watermark guard; the floor is now purely a warm-up/maturity gate on total user
   turns.
2. **`broken_code` / `predict_run` floor lowered 3 → 1.** These are convergent exercises that reach
   a verifiable correct/incorrect state in one turn, so a fast correct solve is high-value evidence,
   not noise.
3. **`pair_coder` floor set to 2 with a hidden-test completion bypass.** New helper
   `_pair_coding_tests_passed` — if the latest hidden-test run passed, the session is summarised
   regardless of turn count (mirrors the summarizer's `_normalize_exercise_outcome_by_kind` signal).
4. Office-hours/`student` stays at 3; `mentor`=1, `mentor_standalone`/`testout`=2 unchanged.

TDD: 6 new tests in `tests/test_maybe_run_pipeline.py` (total-vs-delta, 1-turn broken_code/
predict_run fire, pair_coder floor + pass/fail bypass). File 23/23 pass; related suites
(pipeline_trigger, backstop_sweep, broken_code, hidden_tests, ws_error_handling) green. Full suite:
3 pre-existing failures + 1 order-flaky LTI error, all unrelated (confirmed on clean tree).

## ✅ Exercise-form review fixes: broken-code manager prompt, test-session description, column layout (2026-07-19)

Three issues found while testing exercises in the manager Exercise Configuration UI:

1. **Broken-code form had no Manager prompt field.** Cause: the `manager_prompt` column is
   repurposed to store the three-field answer key (`composeBrokenCodePrompt`), so the broken-code
   branch rendered the answer-key textareas *instead of* a behavioural-guidance field. Fix: added a
   Manager prompt field that folds into the same column under a `## Manager guidance` header
   (compose/parse extended; the section is appended only when non-empty and parse returns the
   `manager_prompt` key only for broken-code input, so pair/predict forms are untouched). Backward
   compatible with legacy keys. `broken_code_persona.md` framing updated so guidance isn't
   mislabelled purely as answer key.
2. **Description not viewable in tested broken-code exercise.** Finding: every session view already
   has an "About" TopBar button + modal, gated on `routeState.exercise.description`. The student
   launch path carries it (`StudentExerciseResponse.description`); the manager **Test** flow
   (`launchTest`) built a minimal exercise object without it, hiding the button. Fix: pass
   `description` into the broken-code / pair-coding / predict-run test navigations.
3. **Create/edit form was one tall 640px column.** Fix: laid the non-predict body out in two
   `.form-col`s inside a `.form-columns` flex container — `flex: 1 1 320px` + `flex-wrap` +
   `min-width: 0`, `align-items: flex-start`. Columns grow independently (a resized field only
   grows its own column, never reflows across the boundary) and collapse to a single stacked
   column on narrow screens with no horizontal scrollbar. Form `max-width` raised to 1024px.

TDD: updated the broken-code form test + added guidance compose/parse round-trip tests and a
test that the Test flow passes `description`. Full frontend suite 99 files / 1342 tests pass;
tsc clean. **Note: prompt-template edit needs a backend restart to take effect.**

## ✅ Fix chat scroll snapping to bottom when the AI reply arrives (2026-07-19)

Bug: after the send-anchoring change (user message lifted to the top of the viewport), the first
AI entry (tool-use notice or reply) snapped the scroll back to the bottom. Root cause in
`frontend/src/components/chat/MessageList.tsx`: the browser fires a `scroll` event for the
anchoring `scrollIntoView`, and `isAtBottom` used a one-sided check
(`replyBottom - viewportBottom <= 40`) that is trivially true when the reply's end is far *above*
the fold — so `atBottomRef` flipped back to `true` and the next append ran `scrollToReplyBottom`.
Fix: pinned now means the reply end is *near* the viewport bottom (`Math.abs(...) <= 40`), so the
anchored reader stays put and the reply streams into the reserved runway below their message.

- TDD: new test "stays anchored when a scroll event fires with the reply end above the fold"
  fires the scroll event jsdom never emits for the mocked `scrollIntoView` (this gap is why the
  original tests missed the bug). Red on old code, green after the one-line fix.
- Full frontend suite: 99 files / 1339 tests pass.

## ✅ Private scratchpad field for JSON personas (2026-07-18)

Gave the `student` (office hours) and `pair_coder` navigator personas a private, cross-turn
memory: an optional `scratchpad` string field in their structured-output schemas. Notes written
there are invisible to the human user but replay to the LLM on later turns, so the persona can
e.g. plant a bug deliberately and not "helpfully" fix it next turn. Planned with the user; shape
chosen over a `write_scratchpad` tool (extra full-context round trip per note) because the repo's
`planned_code` field already proved the pattern: raw assistant JSON is persisted verbatim
(`handlers/student.py` / `handlers/pair.py`) and replayed by `_to_llm_history`, while
`_display_content`, `ResponseMessageExtractor` (streaming), and the chat_service transcript all
surface only `response_message`. So the whole change is schemas + prompts + tests — no new
storage, protocol, or frontend work, and the cached prefix stays byte-stable.

- **Schemas**: `personas/student.py` + `personas/pair_coder.py` — `scratchpad` added last
  (after `response_message`, so stream prefix extraction is unaffected) and **optional** (not in
  `required`) to add deliberate-use friction against habitual filling.
- **Prompts**: `student_persona.md` + `pair_coder_nav_persona.md` — use for deliberate choices the
  future self must not undo (planted bugs, roleplayed misconceptions, multi-step plans); keep
  brief; omit most turns; never allude to it in `response_message`. Nav prompt distinguishes it
  from `planned_code` (withheld code vs. free-form strategy).
- **Tests**: schema shape/order/optionality (red→green), plus regression guards pinning that
  scratchpad-bearing payloads don't stream (`test_json_stream.py`), don't display
  (`test_chat_service_pair.py`), and do replay verbatim to the LLM (`test_popup_marker.py`).
  Full suite: 2073 passed; same 3+1 pre-existing failures as `main` (course-material CLIs, LTI).
- **Known/accepted**: summarizer `_format_transcript` and auto-title send raw assistant JSON to
  pipeline LLM calls, so scratchpad flows there like `planned_code` already does (never
  student-visible). Exports include raw JSON (user's explicit choice). Deferred: mentor scratchpad
  via a silent `write_scratchpad` tool if observed need arises (see plan's Deferred section).

## ✅ Add OpenAI Responses API provider + deployment-wide reasoning-effort knob (2026-07-18)

Added a third built-in LLM provider, **OpenAI (Responses)** (`openai_responses`, `/v1/responses`),
alongside the existing Anthropic and OpenAI (Chat Completions) providers. Motivation: on Chat
Completions the gpt-5.6 family rejects function tools unless `reasoning_effort="none"`, so every
tool-using MIRA persona loses reasoning; the Responses API supports tools **and** reasoning at once.

Design (planned with the user before coding, scratchpad idea decoupled as a separate future feature):
- **Provider** `providers/openai_responses.py`: stateless replay aligned with MIRA's principles —
  `store:false`, no `previous_response_id`, **no hosted tools** (web_search/file_search/
  code_interpreter/computer_use/image_generation/MCP never added to `tools`), reasoning items
  discarded (no `reasoning.encrypted_content`), no reasoning summaries. Translation: `system`→
  `instructions`, messages→typed `input` items (`function_call`/`function_call_output` linked by
  `call_id`, which is surfaced as the internal `tool_use.id`), tools→flat internally-tagged function
  shape (non-strict), `output_config`→`text.format` (non-strict), `max_tokens`→`max_output_tokens`.
  Typed-SSE streaming with the stop-at-first-tool-call rule; usage + incomplete→`max_tokens` mapping.
- **Shared helpers** extracted to `providers/_openai_shared.py` (flatten_system, content_to_text,
  parse_arguments, strip_cache_control), imported by both OpenAI providers.
- **Reasoning effort** is a new deployment-wide config knob (`llm_reasoning_effort`:
  default/minimal/low/medium/high, default `default`). Threaded provider-agnostically:
  `LLMRequest.reasoning_effort` (new field) ← `LLMService._resolve_reasoning_effort` (sentinel
  `default`→None) → Responses provider `reasoning.effort` (omitted on None); other providers ignore
  it. Exposed + validated in `config_routes.py`; selector added to SystemConfigView next to the
  model-quality dropdown. Auto-appears in the provider dropdown via the existing registry endpoint —
  no other FE change. Pricing already matches by model substring, so it covers the new provider.
- **Tests**: `test_openai_responses_provider.py` (37, mirrors the CC provider suite), service
  reasoning-effort resolution (6), route exposure/validation (3), FE selector (2). Full FE suite
  1338 passed, tsc clean. Backend LLM suites green; the 3 pre-existing full-suite failures
  (course-material CLIs, LTI) are unrelated and present on `main`.

## ✅ Anchor-to-top chat scroll with reserved tail room (2026-07-18)

Reworked `MessageList` auto-scroll to fix two regressions: (1) old jump-to-bottom forced phone
users to scroll up to read the top of long replies; (2) the "don't scroll" fix left short replies on
large screens streaming in below the fold, so every message needed a manual scroll down. Adopted the
ChatGPT/Claude pattern.

- **Turn anchor**: when the *student's* message is appended, `scrollIntoView({block:'start'})` lifts
  its top to the top of the viewport; the reply streams into the room below it. A peer/system append
  no longer re-anchors (it appears just under the pinned prompt).
- **Reserved tail room**: a new `.chat-scroll-spacer` (last child of `.chat-messages`) gets an
  imperatively-set `min-height = clientHeight − turnHeight` so the current turn can actually reach
  the top even when the reply is short — the missing piece that caused regression (2). Recomputed on
  every entries change and on window resize.
- **Streaming**: no chase by default; carry the reader only while they're pinned to the reply's
  bottom (`atBottomRef`, tracked via `onScroll`, `BOTTOM_THRESHOLD_PX=40`). A floating
  `.chat-jump-latest` pill appears when content grows below the fold and jumps to the newest text.
- `stickToBottom` (tour) path unchanged. Wrapped `.chat-messages` in `.chat-messages-wrap`
  (transparent flex passthrough) to anchor the pill without it scrolling away.
- **Tests**: rewrote the auto-scroll block (user-append anchors; peer-append doesn't re-anchor;
  no-chase when scrolled up; follows when pinned via stubbed metrics) + a jump-to-latest test.
  MessageList 17/17, full frontend suite 1336 passed, tsc clean, production build OK. In-browser
  streaming feel is worth a manual eyeball (jsdom can't exercise real offsetTop/scrollIntoView).

## ✅ Strip output-only fields from Anthropic content blocks (2026-07-18)

Bug: after the AI called the unlock_editor tool, `complete_with_tools` iteration 2 hit
`400 messages.3.content.0.text.parsed_output: Extra inputs are not permitted`. Cause: the
Anthropic API attaches an output-only `parsed_output` field to returned **text** blocks, and the
SDK response models use `extra="allow"`, so `_to_response`'s `block.model_dump(mode="json")`
serialized it verbatim. That block is appended to `msgs` and replayed as **input** on the next
tool-loop iteration (and persisted via `on_tool_cycle` for future turns) — Anthropic's input schema
rejects the unknown key. Not the tool "ok" signal or an auto user-turn; the tool call is just what
forces the second round-trip that replays the freshly-produced assistant block. Independent of
`output_config` (the field rode along regardless).

- `providers/anthropic.py`: `_to_response` now runs each block through `_sanitize_block`, a per-type
  input-key whitelist (`text`→type/text/citations/cache_control; `tool_use`→type/id/name/input/
  cache_control; other types pass through so thinking-signatures etc. survive). Covers streaming too
  (both paths return via `_to_response`).
- Also `_sanitize_outbound_messages` in `_build_params`: cleans replayed history blocks so
  conversations whose tool cycles were persisted **before** this fix recover instead of 400ing
  forever. `tool_result` and other non-whitelisted blocks pass through untouched.
- **Tests** — 2 new (response-content strip; replayed-history strip with tool_result passthrough).
  Full run 2018 passed; the 3 CLI + 1 LTI failures remain pre-existing (`FakeLLM.current_model`).

## ✅ Classify LLM 401/403 as non-retryable config error (2026-07-18)

Follow-up after diagnosing a mid-conversation `401 invalid_request_error "insufficient
permissions"` on `test_broken_code`. Isolation tests against real api.openai.com with the
deployment key pinned it down: **gpt-5.6-terra specifically** rejects function tools on Chat
Completions (400 without `reasoning_effort=none`; **401 "insufficient permissions" with it**),
while **luna and sol do tool calls fine** with our `reasoning_effort=none` fix, and **terra tool
calls work on the Responses API** (with reasoning intact). So it's an account/project-level,
terra-specific function-calling permission gap — not a MIRA bug and not a general Chat Completions
limit. Tier/account remediation is the operator's call (out of scope here).

Code fix taken: `chat_service` previously funnelled **every** `LLMProviderError` into the
"temporary connection issue… Retry" path — misleading for a 401 that won't fix on retry.

- `on_chat_message` now branches on `exc.status_code`: 401/403 → `_AUTH_ERROR_NOTICE`
  (retryable=**False**, logged as an auth/permission error naming the key/model-permission check);
  everything else (5xx/429/network) keeps the transient retryable path. Rollback of the un-answered
  user turn happens either way.
- **Tests** — 2 new in `test_connection_issue_retry.py` (401 → non-retryable notice; 401 still rolls
  back the user message). Full run 2016 passed; the 3 CLI + 1 LTI failures are pre-existing
  (`FakeLLM.current_model`), unrelated.

## ✅ Fix OpenAI tool calls on gpt-5.6 (reasoning_effort=none) (2026-07-18)

Bug: `complete_with_tools` failed against gpt-5.6 models (luna/terra/sol) with a 400 —
"Function tools with reasoning_effort are not supported … in /v1/chat/completions … set
reasoning_effort to 'none'". MIRA sends no reasoning param, so this was the model's non-none
*default* colliding with function tools on Chat Completions; only the tool-using personas
(`broken_code`, `pair_coder`, `mentor`) were affected.

- **Option A** (chosen over switching to the Responses API — that would drop the in-house /
  OpenAI-compatible-server coverage this provider exists to cover). `_build_params` now sends
  `reasoning_effort="none"` **only** when the request carries tools; tool-less calls (pipeline
  workers, tool-less turns) keep the model's default reasoning.
- Rewrote the now-inverted "watch item" docstring in `providers/openai.py` to record that gpt-5.6+
  *requires* the param with tools.
- **Tests** — 2 new (param present with tools; absent without). Full OpenAI suite 36 passed. The 3
  CLI + 1 LTI failures in the wider run are pre-existing (`FakeLLM.current_model`), reproduced on a
  clean tree — unrelated to this change.

## ✅ Sidebar footer action icons + accessible notification bell (2026-07-18)

Follow-up to the collapsible sidebar: the footer actions now survive the icon rail, and the
notification bell got an accessibility-first redesign.

- **AppShell** — Replay tour / View as User / Log out are now icon+label buttons (`ActionIcon`:
  refresh / eye / door-arrow) with `aria-label`+`title`. The collapsed rail no longer hides the
  footer — buttons become centred icon-only (labels drop, `aria-label` preserves the name and the
  bell's badge stays visible).
- **IssueNotificationBell** — bell icon with a numeric count **badge** (caps "9+"), accent-tinted
  when active. Accessibility uses **redundant cues, never colour alone** (WCAG 1.4.1): the badge is a
  number (reads for colour-blind users / magnifiers), the accent is only reinforcement, and the
  button's accessible name states the count in words — "Notifications, N unread" / "…none unread".
  The badge is `aria-hidden` to avoid a double read-out. Badge text `#fff` on `--accent` (matches
  `.btn-primary`).
- **Tests** — 4 new (badge number + aria-hidden; 9+ cap with exact count in the name; empty-state
  name + no badge; footer actions reachable/labelled when collapsed). Full FE suite 1333 passed; tsc
  clean; build OK.

## ✅ Collapsible desktop sidebar (burger toggle, icon rail, tooltips) (2026-07-18)

Feature 3 of 3. The desktop sidebar could not be collapsed; managers/users wanted more horizontal
space.

- **AppShell** — a burger toggle (`.sidebar-toggle`) in a new `.sidebar-top` row collapses the
  sidebar to a ~60px icon rail (`sidebar--collapsed`) and expands it back (the burger stays in the
  rail). State persists to `localStorage` (`mira:sidebar-collapsed`). Each section renders a
  per-`NavSection.id` `SectionIcon` (house / grad-cap / trend / layers / people / sliders / cog,
  aria-hidden) plus a label span; the button carries `aria-label`+`title` so the accessible name and
  a hover tooltip survive when labels are hidden in the rail. Collapse is gated above the phone
  breakpoint so it never fights the existing slide-in drawer; the toggle is hidden on phone. Footer
  actions hide in the rail (expand to reach them).
- **Tests** — 3 new AppShell tests (toggle collapses/expands + persists; restores persisted collapsed
  state; section buttons keep an accessible label when collapsed). Full FE suite 1330 passed; tsc
  clean; production build OK.

## ✅ Course-config: scope the Modules pane to a selected section (2026-07-18)

Feature 2 of 3. The Modules pane in Course Configuration listed every module flat across all
sections; now a section can scope it, paralleling how a module scopes materials/objectives.

- **CourseConfigView** — section titles are now selectable buttons (`aria-pressed`) that set a new
  `sectionFilterId`; `orderedModules` filters to that section (null = all). The Modules heading
  shows "Modules — {section}" with a "Show all sections" button when scoped, and the empty state is
  section-aware. Selecting a deleted section is dropped on reload. "+ Add Module" pre-selects the
  scoped section in the modal. Section rows gain an `--active` style; `.section-row__title` is now a
  reset button.
- **Tests** — 1 new test (all modules shown, select a section → only its module, "Show all" clears).
  Full FE suite 1327 passed; tsc clean.

## ✅ Exercise-config list: module-scoped filter + create-form prefill (2026-07-18)

Feature 1 of 3 (manager QoL). The Exercise Configuration list previously rendered every exercise
of a kind flat, with no course/module scoping — unbounded over a full course.

- **ExerciseConfigView** — new list filter (course run + module) above the exercise list, backed by
  a dedicated `loadFilterData` (course runs + selected run's modules) loaded once on mount, kept
  separate from the form's own `loadCourseData` so filtering never disturbs an open form. When the
  course has modules the list is **gated** until a module (or the "No module" bucket) is chosen
  (`visibleExercises`); a course with no modules shows everything (legacy path, no filter UI). The
  selection persists to `localStorage` (`mira:exercise-config-filter`) across visits and tab
  switches, so building a course module-by-module keeps its scope. `openCreate` now **prefills** the
  new exercise's course run + module from the active filter (the "No module" bucket seeds nothing).
- **Tests** — 5 new module-filter tests (gate hides list until chosen; filters to the module;
  "No module" bucket; create-form prefill; degraded no-modules path). Updated 8 existing tests for
  the new mount `/courses` fetch + gate (module-less fixtures select "No module"; sequence mocks
  account for the extra fetch; copy-down scopes module-option queries to the form). Full FE suite
  1326 passed; tsc clean.

## ✅ Fix: `.env` never loaded into `os.environ` → "No LLM provider is configured" at startup (2026-07-18)

Bug from the multi-provider refactor. Providers detect their API keys by reading `os.environ`
directly (`AnthropicProvider.is_configured` → `os.environ.get("ANTHROPIC_API_KEY")`, likewise
`OpenAIProvider`), but nothing ever loaded `.env` into the process environment. pydantic-settings
reads `.env` only into the `Settings` object, so a valid `backend/.env` yielded the fail-fast
`RuntimeError: No LLM provider is configured` even with both keys set. Pre-refactor this worked
because the key came off the `Settings` object.

- **Fix** — `config.py`: `get_settings()` now calls `load_dotenv()` (python-dotenv, already present
  via pydantic-settings) before constructing `Settings`, populating `os.environ` from `.env`. Real
  environment variables still win (no override), matching pydantic's env > .env ordering. Guarded by
  `MIRA_DISABLE_DOTENV` so tests stay isolated from a developer's local `.env`.
- **Test isolation** — `tests/conftest.py` `_set_test_env` sets `MIRA_DISABLE_DOTENV=1`. Without it,
  loading the real `.env` (which has `MIRA_LLM_PROVIDER=openai`) leaked into the global `os.environ`
  and flipped the default-active provider, breaking `test_llm_provider_routes`.
- **Tests** — new `tests/test_dotenv_loading.py`: `.env` populates `os.environ`; real env wins over
  `.env`. TDD red→green. Full suite 2015 passed (1 pre-existing Docker-teardown flake in
  `test_lti_routes`, unrelated). End-to-end: simulated startup against the real `.env` →
  `first_configured()` returns `anthropic`, server no longer raises.

## ✅ Multi-provider LLM: plugin author kit, docs, end-to-end verification (session 4/4) (2026-07-18)

Final session of the multi-provider LLM plan (`.scratch/additional_apis/`). Sessions 1–3 built
`LLMService`/`LLMProvider`/registry/discovery + built-in `anthropic`/`openai` + model tiers; this
session is the plugin author kit, doc reconciliation, and verification. Mostly docs — only new code
is the example skeleton.

- **Plugin author kit (`backend/llm_providers/`)** — `README.md`: the drop-in provider guide for an
  in-house-API developer (60-second version, model-tier contract incl. `MODEL_TIERS`/`default_model`
  + `MIRA_MODEL` escape hatch, the full Anthropic-shaped format contract with JSON examples for
  message/tool/response/usage/`output_config` shapes, the easy-to-get-wrong semantics — optional
  streaming, stop-forwarding-at-first-tool-call, ignorable `cache` hint, `LLMProviderError`-only
  failures, one-turn-`generate`, env-only keys + `_`-skip rule, strict-output caveat, git hygiene,
  and the "OpenAI-compatible in-house server needs no plugin — just `OPENAI_BASE_URL`" note).
  `_example_provider.py`: a runnable httpx-based skeleton with TODO markers at every
  institution-specific point, underscore-named so the scanner ignores it (ruff-clean, imports +
  registers when copied without the underscore).
- **Gitignore** — added `backend/llm_providers/*.py` + `!backend/llm_providers/_example_provider.py`
  so real per-deployment plugins stay out of git status noise while the example + README stay
  tracked (verified: `acme.py` ignored, example negated, `README.md` tracked).
- **Docs reconciled** — `backend/CLAUDE.md`: rewrote the `llm/` structure bullet (base/service/
  registry/providers/pricing + tiers + discovery), the prompt-caching section (`cache=True` is now a
  provider hint whose Anthropic impl lives in `providers/anthropic.py`; replay rationale stated
  provider-independently), structured-output (internal Anthropic-shaped `output_config`; providers
  translate; strict-mode caveat), a new "Model selection (quality tiers)" subsection (one
  `llm_model_tier`; old `*_model` keys gone/inert; `MIRA_MODEL` = exact pin), and a new "Adding an
  LLM provider" section pointing at the plugin README. Root `CLAUDE.md`: architecture line + diagram
  now say "LLM provider layer (Anthropic/OpenAI/plugin)" instead of "Claude API (async anthropic
  SDK)", plus a "Using a different LLM provider" note in Running the Application. `.env.example`
  already carried the new env vars (sessions 2–3). Also synced the parallel `AGENTS.md` / `backend/
  AGENTS.md` and removed the stale `test_anthropic_client.py` mention in `tests/conftest.py`; the
  completion-criteria stale grep (`anthropic_client`/`AnthropicClient`) now finds nothing.
- **Verification** — (1) `uv run pytest` 1984 passed / 29 skipped; frontend `npm test` 1321 passed.
  (2) Startup matrix logic verified for all four key combos (only-anthropic / only-openai / both →
  correct `first_configured`; neither → server fail-fast `RuntimeError`). (3) Discovery: copied the
  example to `zz_test_provider.py`, fresh-registry scan picked it up, underscore original skipped,
  deleted. (5) Provider switch resolved from config `llm_provider` (anthropic/openai/None-default),
  incl. fallback when the named provider is unconfigured. (6) Tier mapping per provider
  (anthropic fast/balanced/best → haiku/sonnet/opus; openai → luna/terra/sol; bogus → balanced;
  `MIRA_MODEL` pin bypasses). **Skipped (recorded honestly):** item 4 live student/mentor/pipeline
  turns and the *live* no-restart confirmations of 5–6 — no exported API keys and to avoid unprompted
  billed calls; the routing/recording code paths those turns exercise are covered by the suite +
  deterministic resolution checks above. No bugs surfaced.

## ✅ Model quality tiers: single deployment-wide fast/balanced/best selector (2026-07-18)

Replaced the ~10 hardcoded per-persona/per-pipeline `*_model` config keys (all `claude-sonnet-4-6`,
provider-specific and inert once the active provider changed) with **one** deployment-wide model
quality tier that the active provider maps to a concrete model. Manager picks it in SystemConfigView.

- **Tier contract (`llm/base.py`)** — `MODEL_TIER_NAMES = ("fast","balanced","best")`,
  `DEFAULT_MODEL_TIER = "balanced"`. `LLMProvider` gains `MODEL_TIERS: ClassVar[dict[str,str]]`
  (empty ⇒ every tier falls back to `default_model`), `model_for_tier(tier)` (an instance-level
  exact-model pin wins, else the tier map, else `default_model`), and classmethod `tier_models()`
  for the UI. Built-ins: Anthropic `fast/balanced/best = claude-haiku-4-5 / claude-sonnet-4-6 /
  claude-opus-4-8`; OpenAI `gpt-5.6-luna / gpt-5.6-terra / gpt-5.6-sol`. OpenAI's `MIRA_OPENAI_MODEL`
  is now stored as `_model_pin` (overrides all tiers).
- **Resolution (`llm/service.py`)** — new `llm_model_tier` config key drives it. `_resolve_tier()`
  (config → validated → balanced), `_resolve_model(provider)` = `self._model` pin or
  `provider.model_for_tier(tier)`, and `current_model()` for call sites that need the concrete id
  up front (pipeline audit rows). `complete`/`complete_with_tools` now resolve `model or
  _resolve_model(provider)`. `LLMService(model=...)` and `MIRA_MODEL` are now an **optional exact
  pin** (default None) that bypasses tiers; `config.py` `model: str | None = None`.
- **Call sites** — personas (student/pair/broken_code/predict_run/mentor/assessor handlers +
  chat_service greetings) no longer pass a `model`; they delegate to the service tier (removed
  `ChatService._model_for`). Pipeline workers (summarizer, objective extraction, material indexing,
  module review, assignment digest) `_resolve_model()` now returns `self._model or
  current_model()`; dropped their `_MODEL_CONFIG_KEY` reads. `CONFIG_DEFAULTS` drops the 8 `*_model`
  keys, adds `llm_model_tier=balanced` (stale rows on existing DBs are inert — code no longer reads
  them).
- **REST (`config_routes.py` + `registry.py`)** — `ProviderInfo`/`GET /manager/llm/providers` now
  carry each provider's `tiers` map plus top-level `model_tier_names` + current `model_tier`;
  `PATCH /manager/config` validates `llm_model_tier` ∈ names (400 otherwise).
- **Frontend** — SystemConfigView's LLM section becomes "LLM Provider & Model": a **Model quality**
  `<select>` (fast/balanced/best) whose option labels show the *active provider's* concrete model
  (e.g. "Balanced — claude-sonnet-4-6") and re-label when the provider draft changes; saves
  `llm_model_tier` via PATCH. Dead per-role keys removed from `HIDDEN_KEYS`, `llm_model_tier` added.

Decisions (Alan): **one tier for everything** (batch pipelines follow the same selection, not pinned
to fast); Anthropic "best" = Opus 4.8. Tests: rewrote the former per-role override tests
(config_repository, summarization, material_indexing, objective_extraction, broken_code) to tier
behavior; added tier resolution cases to `test_llm_service.py`, tier map to `test_openai_provider.py`
+ `test_pricing`-adjacent, route tier cases to `test_llm_provider_routes.py`, and 3 SystemConfigView
cases. Backend **1984 passed, 29 skipped**; frontend **1321 passed**; `tsc` clean. `.env.example`
`MIRA_MODEL` note updated; next-session prompt (`.scratch/…/04`, untracked) extended to document tiers.

## ✅ Multi-provider LLM Session 3: built-in OpenAI provider (2026-07-18)

Ran `.scratch/additional_apis/03_openai_provider.md` (step 3 of 4). No DB/protocol change. Added
`openai==2.46.0` (`uv add openai`).

- **`llm/providers/openai.py`** (new) — `OpenAIProvider(LLMProvider)`, `name="openai"`,
  `@register_provider`, the only module besides `anthropic.py` allowed to import `openai`. Uses
  **Chat Completions** (`AsyncOpenAI().chat.completions.create`), not the Responses API: MIRA replays
  a full stateless message list each call (maps 1:1) and Chat Completions is the compatibility surface
  for vLLM/Ollama/LiteLLM/in-house gateways — with `OPENAI_BASE_URL` this one provider also covers an
  institution's OpenAI-compatible server. Translation internal (Anthropic-shaped) ⇄ OpenAI: system
  str/block-list → one leading `system` message (block lists flattened, `cache_control` stripped);
  assistant `tool_use` → `tool_calls`; user `tool_result` → **one `role:"tool"` message per**
  `tool_call_id`, ordered immediately after the assistant call, trailing user text as its own message
  (footgun 2); tools → `function`/`parameters`; `output_config` → `response_format` json_schema
  **non-strict** (footgun 3 — MIRA's summarizer schema uses `minLength`, unsupported by strict; persona
  schemas left untouched per spec); `max_tokens` → **`max_completion_tokens`** (gpt-5.x rejects the
  legacy param); `cache` hint ignored, no cache params outbound. Response: content → text/`tool_use`
  blocks (arguments `json.loads` failures wrapped as `LLMProviderError`, footgun 4), `finish_reason` →
  `stop_reason` (`stop`→`end_turn`, `tool_calls`→`tool_use`, `length`→`max_tokens`, else passthrough),
  usage `prompt/completion_tokens` + `prompt_tokens_details.cached_tokens` → cache_read (cache_creation
  0). Streaming: `stream=True` + `stream_options={"include_usage": true}` (footgun 5), forwards text
  deltas until first `tool_calls` chunk then suppresses; assembles tool calls by `index`; `openai.APIError`
  hierarchy wrapped into `LLMProviderError` (status/type/request_id/message).
- **`default_model = "gpt-5.6-terra"`** — balanced mid-tier of the current gpt-5.6 generation (parallels
  the Anthropic sonnet-tier default); `MIRA_OPENAI_MODEL` overrides it on the instance. Verified current
  model line + per-MTok pricing from the OpenAI docs (July 2026).
- **`llm/pricing.py`** — `resolve_rates` now spans providers: ordered OpenAI substring table
  (gpt-5.6 sol/terra/luna, gpt-5.5, gpt-5.4 + -mini/-nano, most-specific-first) with cached-input
  discount as cache_read and cache_creation = input (OpenAI doesn't bill cache writes). Unknown names
  still fall back to Sonnet (conservative). Docstring updated.
- **Config (env-only)** — `OPENAI_API_KEY` (drives `is_configured()`), optional `OPENAI_BASE_URL`,
  optional `MIRA_OPENAI_MODEL`; commented in `.env.example`. Registered as built-in via
  `providers/__init__.py`, so `GET /manager/llm/providers` lists it automatically.

Tests: new `test_openai_provider.py` (33 — request/response/streaming translation, multi-tool split &
ordering, cache stripping, JSON-arg failure, finish_reason table, usage mapping, two-cycle round-trip,
registry + env config) + OpenAI cases in `test_pricing.py` (4) + `test_llm_provider_routes.py` (1).
Backend **1974 passed, 29 skipped**. `grep` confirms `import openai` only in `providers/openai.py`.

**No live smoke performed: `OPENAI_API_KEY` is not set in this session's environment.** The end-to-end
student/mentor turns against a real OpenAI backend remain unverified — run them once a key is available
(session 4 covers end-to-end verification).

## ✅ Multi-provider LLM Session 2: registry, drop-in discovery, in-app selection (2026-07-18)

Ran `.scratch/additional_apis/02_registry_and_selection.md` (step 2 of 4). No DB/protocol change.

- **`llm/registry.py`** (new) — `ProviderRegistry` holds provider *classes* by `name`, order-
  preserving, and instantiates lazily via `cls.create()` (one cached instance each). `register()`
  is a decorator that rejects duplicate names; `get()` raises `KeyError` for unknowns;
  `available()` → `[ProviderInfo(name, display_name, configured)]`; `first_configured()` picks the
  earliest configured provider (built-ins first). `load_external_providers(dir)` scans `*.py`
  (skips `_`-prefixed), imports each via `importlib.util` under a unique `mira_llm_plugin_<stem>`
  module name, logs one INFO per loaded provider / one ERROR+traceback per broken file — a plugin
  that raises on import is skipped, never fatal. Process-wide default registry + a redirectable
  `register_provider` decorator (a scan retargets it via a stack, so plugins write plain
  `@register_provider` while tests discover into isolated registries).
- **ABC (`base.py`)** — added `default_model` + abstract classmethods `is_configured()` / `create()`.
  `AnthropicProvider` checks `ANTHROPIC_API_KEY`, builds itself from env, carries
  `@register_provider`; built-ins register on import of `llm/providers`.
- **Selection (`service.py`)** — `LLMService` now takes a `registry` + `env_provider`; resolves the
  provider **once per public call** (config `llm_provider` → env `MIRA_LLM_PROVIDER` → `"anthropic"`),
  falling back to the first configured provider (ERROR-logged) on an unknown/unconfigured selection,
  and raising `LLMProviderError` when none is configured. Resolve-once holds across a whole tool loop.
  Directly-injected `provider=` still works (test/single path). Model default now chains to the
  active provider's `default_model`.
- **Settings** — `anthropic_api_key` is now `str | None`; new `MIRA_LLM_PROVIDER` /
  `MIRA_LLM_PROVIDER_DIR` (default `llm_providers`). `server.py` lifespan builds the registry, scans
  the plugin dir, and **fails fast** if no provider is configured (message lists what it looked for).
- **REST** — `GET /manager/llm/providers` (manager-gated) returns `{name, display_name, configured,
  active}` using the same resolution order; `PATCH /manager/config` now rejects (400) an
  `llm_provider` value that isn't a registered *and configured* provider.
- **Frontend** — `SystemConfigView` gains an "LLM Provider" section (above Settings): a `<select>`
  fed by the new endpoint, unconfigured providers `disabled` with "(no API key configured)", saving
  PATCHes `/manager/config`; `llm_provider` added to `HIDDEN_KEYS`; HelpIcon notes keys are env-only.

Tests: new `test_llm_registry.py` (15) + `test_llm_provider_routes.py` (8) + resolution cases added
to `test_llm_service.py`; frontend `SystemConfigView.test.tsx` provider-section cases. Backend
**1936 passed, 29 skipped**; frontend **1318 passed**; `tsc` clean. Manual flow (verified via the
route tests through the app lifespan): manager opens System Configuration → sees "Anthropic (Claude)"
configured + active. With no `llm_providers/` dir the startup scan is a no-op. `.env.example` updated.
📋 Next: session 3 (`03_openai_provider.md`) — built-in OpenAI provider (translation, streaming,
tools, structured output, usage, pricing); it will surface in this same UI as a second option.

## ✅ Multi-provider LLM Session 1: split AnthropicClient into LLMService + LLMProvider (2026-07-18)

Ran `.scratch/additional_apis/01_provider_abstraction.md` — pure refactor, no behavior/DB/frontend
change. Split the old `llm/anthropic_client.py` into three seams:

- **`llm/base.py`** — internal wire contract: `LLMRequest`/`LLMResponse`/`LLMUsage` dataclasses
  (Anthropic-shaped, plain dicts), the `LLMProvider` ABC (`generate(request, on_delta) -> LLMResponse`,
  one turn), and the MIRA errors `LLMProviderError` / `DailyCapExceededError` / `MaxTokensExceededError`.
- **`llm/service.py`** — `LLMService` (injected everywhere as `llm`). Owns all MIRA policy:
  daily-cap check (incl. the per-iteration re-check in the tool loop), usage recording + trace,
  config-driven defaults, the whole `complete_with_tools` loop + callbacks, max-tokens raising,
  structured error logging (now keyed off `LLMProviderError` fields). `complete()` /
  `complete_with_tools()` keep **identical signatures/semantics** — call sites only changed type hints.
- **`llm/providers/anthropic.py`** — `AnthropicProvider`, the only module that imports `anthropic`.
  Owns SDK param assembly, the `cache=True` breakpoints (`_system_with_cache`/`_messages_with_cache`
  moved verbatim), streaming (delta suppression once `tool_use` starts), SDK-content → plain-dict
  conversion via `model_dump(mode="json")`, and `APIError` → `LLMProviderError` wrapping.

Footguns handled: tool-loop now appends plain-dict content directly (persisted `content_json` shape
stays byte-identical — proven by a service test asserting exact `type/id/name/input` +
`type/tool_use_id/content` keys); `request_logger._response_to_dict` now serialises the `LLMResponse`
dataclass via `asdict` (still never raises). Wired `server.py` + 3 CLI scripts to
`LLMService(provider=AnthropicProvider(...))`; retooled the `except APIError` guards in
`chat_service.py` / `ws/routes.py` (and their fakes) to `LLMProviderError`.

Tests restructured: new `test_llm_service.py` (fake-provider service behavior) +
`test_anthropic_provider.py` (patched-SDK translation) replace `test_anthropic_client.py`;
`test_daily_cap.py` ported to `LLMService`. Full suite green: **1905 passed, 29 skipped**.
`import anthropic` now appears only in `llm/providers/anthropic.py`; no `AnthropicClient` remains.
📋 Next: session 2 (`02_registry_and_selection.md`) — provider registry + in-app selection.

## ✅ Multi-provider LLM support: design settled + implementation plan written (2026-07-17)

Planning-only session (no code changes). Goal: let a deployment use OpenAI, an
OpenAI-compatible in-house server, or a custom institutional API instead of Anthropic.
Decisions approved by Alan: env-var-only API keys; the existing Anthropic message/tool-block
shape becomes MIRA's internal wire format (zero migration — persisted `content_json` tool
cycles already use it); one active provider per deployment, selected in-app via config key
`llm_provider` (no restart); plugin discovery via a drop-in `backend/llm_providers/` dir.

Architecture: split `AnthropicClient` into a provider-neutral `LLMService` (daily caps,
usage/trace, tool loop, callbacks — unchanged public `complete`/`complete_with_tools`
signatures) over an `LLMProvider` ABC (`generate()` = one turn); built-in `anthropic` and
`openai` providers (OpenAI via Chat Completions + `OPENAI_BASE_URL`, which also covers
vLLM-style in-house servers).

Wrote the plan + 4 self-contained session prompts to `.scratch/additional_apis/`
(`00_overview.md` through `04_docs_and_verification.md`): 1 refactor/abstraction,
2 registry + discovery + in-app selection UI, 3 OpenAI provider, 4 docs/plugin
guide/end-to-end verification. 📋 Next: run session 1 (`01_provider_abstraction.md`).

## ✅ Sandbox setup-script: env propagation, debug-tool fix, mentor smoke test (2026-07-17)

Investigated a manager report that the setup (before_script) "didn't do what I expected" — files
it created weren't visible to hidden tests, and env vars didn't propagate. Root causes + fixes:

- **Debug tool skipped setup entirely (the reported bug).** The manager "Run hidden tests"
  diagnostic (`POST /exercises/debug/hidden-tests`, ad-hoc and saved-exercise) explicitly
  `pop`ped `before_script`, so the setup script never ran there — `touch a.txt b.txt` + `ls`
  showed nothing; a tarball created in setup was absent for the candidate. Now both endpoints
  forward the setup script (stored value for saved; editor's unsaved text for ad-hoc, sent from
  `ExerciseConfigView`), and the internal setup-failure marker is stripped from returned output.
- **Env vars didn't propagate (design gap).** `run.sh` ran setup as a child (`sh before.sh`), so
  exported vars died with it. Now setup is sourced inside a child `sh -c` that dumps its exported
  env (`export -p`) for `run.sh` to re-import before exec'ing the student. Vars propagate (incl. to
  a Python student across exec); classification is preserved; a stray `exit` in setup can't
  silently skip the student (safe degradation).
- **Mentor gate.** `create_exercise` now smoke-tests before_script end-to-end (setup + trivial
  student marker) before reporting success; a broken sandbox blocks creation with an actionable
  error instead of reaching the first student.
- Verified all three user scenarios in a real container (ls, tarball untar, env var). Expanded the
  sandbox-script mouseover help. TDD throughout; backend 1897 passed (1 unrelated flaky Docker
  teardown), frontend ExerciseConfigView 52 passed, tsc clean.

## ✅ Theme the native datetime-picker popup (color-scheme) (2026-07-17)

Follow-up to the form-control styling: clicking the calendar glyph opened a light-mode native
picker on dark themes. The popup/scrollbars/`<select>` option lists are UA-rendered and only obey
the CSS `color-scheme` property, so regular CSS couldn't reach them.

- `tokens.css`: `:root` now declares `color-scheme: dark` (Carbon default + slate/ember/obsidian
  inherit it); the four light themes (daylight, parchment, studio, chalk) set `color-scheme: light`.
  This keeps every native control — datetime pickers, select popups, scrollbars, spin buttons — in
  sync with the active theme app-wide, not just the availability panel.
- Removed the now-obsolete `::-webkit-calendar-picker-indicator { filter: invert(1) }` hack from
  `exercise-config.css`: with `color-scheme` set, the browser renders the glyph correctly for the
  theme, and the invert would have double-flipped it (invisible on dark, wrong on light).
- Pure CSS; frontend `vite build` green.

## ✅ Fix unstyled/overflowing form controls in config UIs (2026-07-17)

Manager-reported styling gaps after the section code-language work:

- **Availability Debug panel (`ExerciseConfigView`).** Its `<select>` (Exercise) and
  `<input type=datetime-local>` (Datetime) rendered as white-bg/black-text native controls because
  the panel is a sibling of `.exercise-form`, not a child, so the form-scoped control styling never
  reached it. Added `.availability-debug-panel` label/select/input rules (surface2 bg, border, token
  colours, focus ring) in `exercise-config.css`, plus an inverted `::-webkit-calendar-picker-indicator`
  so the date picker glyph is visible on dark UI.
- **Course sidebar section controls (`CourseConfigView`).** `.course-modules-sidebar` lives outside
  `.course-panel`, so the section-language `<select>`, the "New section title" `<input>`, and the
  add-form language `<select>` were all unstyled native white. Styled `.section-row__lang` and
  `.section-add input/select` with tokens + focus ring in `course-config.css`.
- **Section-row overflow.** After the language select was added, `.section-row` (title + lang select +
  ▲▼✎× buttons) overflowed the narrow sidebar. Row now `flex-wrap`s, title is `flex: 1 1 auto;
  min-width: 0`, actions are `flex: 0 0 auto; margin-left: auto`, icon buttons/`.record-delete-btn`
  shrunk to ~26px, and the lang select is capped at `max-width: 96px`. Actions wrap below the title
  when space is tight instead of spilling past the container.
- All changes are token-based (theme-aware for light + dark). Pure CSS; frontend `vite build` green.

## ✅ Exercise-form code panels: fix highlighting/all-caps/autocomplete + language tiers (2026-07-17)

Manager feedback on the code-entry fields in exercise creation forms (`CodeField`, a CodeMirror 6
editor shared with the live `EditableCodePanel`): text showed all-caps, syntax highlighting was
absent, and the autocomplete dropdown suggested language keywords / shell commands instead of
anything useful.

- **Root causes found.** (1) All-caps + wrong typography: every `CodeField` renders inside an
  `.exercise-form label`, whose `text-transform: uppercase` / `letter-spacing` / `font-weight: 600`
  cascaded into `.cm-content`. (2) No syntax highlighting: `miraTheme` was built with `styles: []`,
  an empty highlight style that suppresses token colours entirely (verified red→green in tests).
- **Part A done.** `codeSetup.ts` `miraTheme.styles` now maps the common lezer tags to a GitHub-dark
  palette (fixes highlighting in the forms *and* the live panels, which share the theme).
  `CodeField` basicSetup sets `autocompletion: false` (kills the dropdown) but keeps
  `closeBrackets: true` (so "(" still auto-closes). `exercise-config.css` `.code-field` resets
  `text-transform`/`letter-spacing`/`font-weight`/`color` so the editor shows native code styling.
  Tests: CodeField gains highlight-span + no-autocomplete-tooltip assertions; code + ExerciseConfig
  suites green (96 passing).
- **Part B done: language tiers (copy-down).** Section gets a concrete `language` (default python),
  module gets a nullable `language` (null = inherit section), exercise keeps its concrete
  `starter_code_language` but the form pre-fills it (copy-down default) from module ?? section ??
  python until the author overrides it (existing exercises keep their stored value). Backend:
  schema + repo + `CodeLanguage` literal on Section/Module request models (422 on bad value) +
  package import round-trip. Frontend: section language select (row + add-form) and module
  language select ("Inherit from section (X)") in CourseConfigView; ExerciseConfigView resolves
  and copy-downs the default, marks manual overrides, and defaults new Predict&Run snippets to the
  resolved language. Sandbox setup script stays bash.
- **Verified end-to-end.** Backend on a fresh DB: real HTTP drive of section/module language
  create/update/inherit/override + 422 on unsupported language + course-detail payload. Browser
  (Playwright): the Pair Coding starter-code panel renders lowercase (text-transform:none),
  syntax-highlighted (def/return red, string blue), auto-indented, with bracket auto-close intact
  and **no** autocomplete dropdown. Full suites: backend 1917 passing (1 unrelated Docker-teardown
  flake), frontend 1315 passing, tsc clean.
- **Heads-up for existing DBs.** The project dropped migrations (schema.sql is the source of
  truth), so the two new columns won't appear on an already-created `mira.sqlite` — recreate the
  dev DB (or manually `ALTER TABLE … ADD COLUMN`) or the course-detail/section/module endpoints
  will error on the missing `language` column.

## ✅ Easier exercise testing: card "Test" button + "Return to exercise configuration" (2026-07-17)

A manager reported that while test-driving an exercise there was no quick way back to the config
form (they had to go Content → Exercise configuration by hand), and that testing an exercise
required opening its edit form and scrolling to the Test button.

- **"Return to exercise configuration" button while test-driving.** `TopBar` gained an optional
  `onReturnToConfig` prop rendering the button. Each live test-session view (`OfficeHoursView`,
  `PairCodingView`, `BrokenCodeView`, `PredictRunView`) detects test mode via
  `routeState.exercise.testDraftId != null` and wires the button to `navigate('exercise-config')`
  (the open form is already snapshotted to localStorage, so it restores exactly as left).
  `PersonaSelectView` (the TA test-mode landing between sessions) shows the same button in its
  header when `testDraftId` is set.
- **Carry `testDraftId` through pair/broken/predict launches.** `ExerciseConfigView.launchTest`
  now includes `testDraftId` on the exercise object for those kinds too (TA already did), so the
  views can distinguish a manager test-run from a real student session.
- **Card "Test" button.** Exercise cards now have Edit · **Test** · Delete. `startTestFromCard`
  calls `openEdit(ex)` then sets `pendingTestId`; an effect launches the test once the form state
  has settled (so `buildExercisePayload` sees the populated form), testing the *saved* row
  (`source_exercise_id` = card id) with one click.
- **Tests.** `TopBar` (button present/absent + click), `PersonaSelectView` (return button in/out of
  test mode), `OfficeHoursView` (button gated on `testDraftId` + navigates), `ExerciseConfigView`
  (card Test → test-draft with `source_exercise_id` → navigate). Full suite: 1312 passing, tsc clean.

## ✅ Sliding sessions (keep active authors logged in) + redirect-to-login on 401 (2026-07-17)

A manager reported anxiety about losing exercise-authoring progress: the JWT had a **hard 2 h
absolute TTL** with no renewal, so even an actively-used long authoring session was cut off, and the
manager CRUD views only surfaced the resulting 401 as a silent `Save failed (401)` error string
rather than routing to login.

- **Backend — sliding session (`auth/tokens.py`).** Replaced the fixed `EXPIRY_HOURS = 2` with two
  clocks: `IDLE_TIMEOUT_MINUTES = 60` (the token `exp`, renewed on activity) and
  `ABSOLUTE_CAP_HOURS = 12` (a `cap` claim baked at first login). `create_access_token(user, cap=None)`
  clamps `exp` to never exceed `cap`. New `refresh_access_token(token)` re-issues a token that resets
  the idle window but **preserves the original cap** (so the session still dies at 12 h), returning
  `None` (→ 401) when the idle window has lapsed or the cap is reached. `_decode_valid` factored out
  and shared by decode + refresh. New `POST /auth/refresh` endpoint (`auth/routes.py`).
- **Frontend — activity keepalive.** `auth.refreshSession()` calls `/auth/refresh`, stores the new
  token, and on 401 clears auth + navigates to login (mirrors `authedFetch`). New
  `lib/sessionKeepalive.ts` listens for user activity (throttled to ≤1 refresh / 5 min, well inside
  the 60 min idle window) and slides the session forward; started/stopped in `App.tsx`. Going idle
  stops refreshes, so an abandoned tab still expires.
- **Frontend — redirect on 401.** The manager authoring/CRUD views (`ExerciseConfigView`,
  `CourseConfigView`, `SystemConfigView`, `UserManagementView`, `CoursePackagesView`,
  `IssueReportsView`, `IssueNotificationBell`) bypassed the centralized 401 handling by calling raw
  `fetch` with a local `authHeaders()`. Swapped all ~70 call sites to `authedFetch` (a strict
  superset — same headers, adds clear-token + redirect-to-login on 401). `ExerciseConfigView` already
  snapshots the open form to localStorage, so a 401→login→return round-trip preserves the draft.
- **Tests.** Backend: idle-exp/cap-clamp, refresh cap-preservation, refresh-None for idle-expired and
  cap-reached tokens, `/auth/refresh` endpoint (valid/missing/invalid); updated `test_2h_ttl` →
  `test_sliding_session_ttls`. Frontend: `refreshSession` (success/401/network/no-token) +
  `sessionKeepalive` (throttle, no-token, tour, stop); added `authedFetch` to the affected view-test
  auth mocks. Full suites green: backend 1914 passed (1 pre-existing unrelated LTI teardown flake,
  passes in isolation), frontend 1305 passed.

## ✅ Remove LLM screening of exercise `manager_prompt` (keep runtime wrapping) (2026-07-17)

A manager reported a legitimate TA-office-hours `manager_prompt` ("Push the user towards stating
the functional significance… be careful not to reveal the answer") being rejected on save by the
Haiku screener as "commands to an AI". That is exactly what `manager_prompt` is *for* — behavioural
guidance from a privileged author — so the save-time content screener was a category error:
managers already have full exercise CRUD, and the mentor-tool path self-scopes created exercises to
the author (`target_user_id=user_id`), so injection there can only affect the author's own sessions.

- **Removed Layer B (save-time screener).** Deleted `exercise/service.py`
  (`screen_exercise_content`) and `prompts/pipeline_workers/screen_manager_prompt.md`. Dropped the
  three call sites: `POST /exercises`, `PUT /exercises/{id}` (`exercise/routes.py`), and the mentor
  `create_exercise` tool (`orchestration/tools/mentor.py`). Removed now-dead `_llm_client` /
  `_prompt_loader` route helpers.
- **Kept Layer A (runtime containment).** `manager_prompt_block()` still wraps the prompt in
  `<exercise_instructions>` with the "core persona instructions take precedence" preamble — the
  durable defense that actually protects persona instructions at inference time.
- **Tests.** Rewrote `test_manager_prompt_screening.py`: retained the wrapping assertions; added
  Part B proving the screener module is gone and that a behavioural-guidance prompt now saves via
  HTTP (create + update) and the mentor tool without any screening LLM call. Removed the obsolete
  fail-closed screener test in `test_mentor_standalone_tool_executor.py`. Updated `backend/CLAUDE.md`
  and `backend/prompts/CLAUDE.md` pipeline-worker notes. Full suite: 1906 passed (1 pre-existing
  unrelated LTI teardown-ordering error, passes in isolation).

## ✅ TA office hours — decouple mastery scope from completion (per-topic objectives/criteria + expected answers) (2026-07-17)

Reworked TA office-hours authoring so a topic's **mastery scope** (objectives/criteria) and its
**expected answers** (AI stopping point + completion flag) are fully independent. Mastery is scored
only against the instructor's criteria; expected answers never re-define the evidence floor. Each
office-hours topic now carries its own scope, matching how each topic runs as its own AI session.
Greenfield — no data migration (no existing exercises in production).

- **Data model (`exercise/routes.py`).** `TaTopic` gains `objective_references: [{objective_slug,
  criterion_uids}]` (per-topic mastery scope) and `expected_answers: [str]`; the old
  `TaExpectedComponent` (`{objective_slug, component}`) is gone. `_ta_topics_to_reference_storage`
  validates each topic (≥1 objective, ≥1 expected answer, approved slugs) and derives the
  exercise-level `objective_ids_json` + `objective_criteria_uids_json` as the **union** across topics
  (whole-rubric wins over a subset for a shared slug). The three `objective_criteria_uids_json = "{}"`
  overrides (create/update/test-draft) are removed.
- **Per-topic extraction scope (`summarization/summarizer.py`).** New `ProfileRepository.
  get_session_topic_uid` + `_ta_topic_objective_refs` resolve the session's topic to its own
  objective_references; `_tiered_objectives_for_exercise(..., primary_slugs=…)` and `selected_uids_by_slug`
  now scope each office-hours session to that topic's criteria (no more whole-exercise `not_observed`
  flooding). `ta_topic_completion` drops `objective_slug`; completion signals are written with **no
  objective/criterion link** (the criterion roll-up ignores them — they drive only the completion flag
  and debrief). `_normalize_ta_topic_completion` keys by expected-answer text.
- **Persona + prompts.** `student.py` `_format_ta_topic` lists expected answers as plain bullets; the
  `ta_completion` section of `extract_learning_evidence.md` and the `kind_ta_office_hours` section of
  `draft_exercise.md` describe answers vs. objectives; the drafter emits per-topic `objective_slugs` +
  `expected_answers`. The mentor `create_exercise` tool takes per-topic `objective_slugs` +
  `expected_answers` (whole-objective scope; the manager form offers criteria).
- **Frontend (`ExerciseConfigView.tsx`).** Each topic renders its own criteria-mode `ObjectivePicker`
  (mastery scope) plus a plain expected-answers text list (add/remove). The now-unused `multi` mode is
  deleted from `ObjectivePicker`; the Draft-with-AI apply maps the new per-topic draft shape.
- **Tests.** Migrated every `ta_topics` fixture across ~18 backend files + 1 frontend file to the new
  shape; added route tests (per-topic union columns, ≥1 objective/answer validation, criterion
  round-trip), a frontend per-topic criterion test, and a mentor-tool stored-shape assertion. Backend
  1915 passed (1 pre-existing unrelated LTI teardown error); frontend 1297 passed; tsc clean.

## ✅ Canvas LTI 1.3 — Session 04: iframe embedding headers, cookie posture & deployment doc (2026-07-16)

Final MVP session (spec: `.scratch/canvas_integration/prompts/04_embedding_deploy.md`). Makes MIRA
**embeddable inside the Canvas iframe** and documents the deployment. Backend-only; the `/ws` Origin
check and the launch flow are untouched.

- **`lti/embedding.py` (new) — frame-embedding helpers.** `origin_of` reduces a URL/bare host to a
  `scheme://host[:port]` origin (drops path/query, assumes https for bare hosts, rejects non-http(s));
  `compute_frame_ancestors` builds the ordered, de-duplicated Canvas origin list from each
  registration's `issuer` + `auth_login_url` host plus optional config extras;
  `frame_ancestors_header_value` prepends `'self'`. `X_FRAME_OPTIONS_VALUE = "SAMEORIGIN"` (never DENY).
- **`server.py` — introduces the clickjacking posture MIRA never had.** A `@app.middleware("http")`
  stamps **every** response with `Content-Security-Policy: frame-ancestors 'self' [https://<canvas-host>…]`
  and `X-Frame-Options: SAMEORIGIN`. Unconfigured ⇒ `frame-ancestors 'self'` (deny-by-default, strictly
  safer than today's *no header*); configured ⇒ `'self'` + the registration's Canvas origin — never a
  wildcard. The ancestor list is computed **once at startup** (`list_all()` in lifespan → `app.state.
  lti_frame_ancestors`) since registrations are static after the env seed. Modern browsers let the CSP
  directive win over XFO, so the Canvas iframe works while legacy proxies still honor XFO.
  `_warn_once_if_missing_proxy_headers` logs one warning when an `https://` `MIRA_PUBLIC_BASE_URL` sees
  plain-`http` requests without forwarding headers (the `--proxy-headers` tell, review G4).
- **`config.py` — `MIRA_LTI_FRAME_ANCESTORS`** (optional, comma-separated) → `lti_frame_ancestors_list`:
  extra framing hosts for institutions whose course pages render on a host ≠ the LTI issuer
  (e.g. `school.instructure.com` vs `canvas.instructure.com`). Bare hosts treated as https; no wildcard.
- **Cookie posture verified (not changed).** New tests confirm the launch round trip's **only**
  `Set-Cookie` is the Session-03 best-effort `lti_state` state-binding cookie (`SameSite=None; Secure;
  HttpOnly`), that `/lti/launch` and `/lti/exchange` set no cookie, and that the cookie-free path stays
  primary (already covered by Session 03's absent-cookie test).
- **`.env.example`** — documents the reverse-proxy `--proxy-headers --forwarded-allow-ips=<proxy-ip>`
  requirement (per-IP rate limits collapse into one global bucket otherwise), that `MIRA_PUBLIC_BASE_URL`
  must be https and its host must be in `MIRA_ALLOWED_ORIGINS` (MIRA's own origin, **not** Canvas's), the
  new `MIRA_LTI_FRAME_ANCESTORS`, and the proxy-injected-XFO override note. **`docs/canvas-lti-setup.md`
  (new)** — operator runbook: keypair gen, the exact URLs for Canvas, Developer-Key-field → env/registration
  mapping, seeding the registration, single-course scoping (+ `context_id` pinning), privacy level,
  proxy-headers as a hard step with a verify line, and the framing headers.
- **Tests:** `test_lti_embedding.py` (helper units), `test_security_headers.py` (deny-by-default on the
  unconfigured app), and additions to `test_lti_launch_flow.py` (configured SPA/LTI headers carry
  `frame-ancestors 'self' https://canvas.instructure.com` + `SAMEORIGIN`, never DENY/wildcard; cookie
  posture). Full backend suite green (1886 passed, 27 skipped). No `CORSMiddleware` added; `/ws` Origin
  check unchanged. *Follow-up:* baseline `default-src` CSP (XSS backstop for localStorage JWTs) deferred —
  enumerating the built bundle's needs wasn't cheap enough this session.

## ✅ Canvas LTI 1.3 — Session 03: launch flow (`/lti/login` + `/lti/launch` + ticket exchange) + SPA landing (2026-07-16)

Third session (spec: `.scratch/canvas_integration/prompts/03_launch_flow.md`). Wires the full
LTI 1.3 SSO launch **end-to-end**, tying Session 01 (verify/registration/state store/keypair) and
Session 02 (JIT provisioning) into a working browser round trip. Feature stays **dormant** unless
`MIRA_PUBLIC_BASE_URL` is set (launch endpoints 404 otherwise, like `/lti/jwks` without a key).

- **`lti/routes.py` — three new endpoints (rate-limited `20/minute` per IP; the only unauthenticated
  POST surfaces besides `/auth/login`):**
  - `GET|POST /lti/login` — resolves the registration by `(iss[, client_id])`, **rejects an unknown
    issuer with 400 *before* minting any state** (review V2), then mints cookie-free `state`/`nonce`
    (Session 01 `LaunchStore`) and 302s to the platform auth URL with the OIDC params (`scope=openid`,
    `response_type=id_token`, `response_mode=form_post`, `prompt=none`, `redirect_uri` from config).
    Also sets a best-effort `SameSite=None; Secure; HttpOnly` cookie carrying `sha256(state)` (V3).
  - `POST /lti/launch` — verifies the `id_token` (Session 01 verifier), consumes+matches `state`/`nonce`
    (unknown/replay/expiry → 401), checks message type is `LtiResourceLinkRequest` (else 400),
    **pins the Canvas `context_id` on first launch and 403s a different course thereafter** (V1),
    **ignores `target_link_uri`** (always lands on the fixed SPA route — no open redirect, V6),
    JIT-provisions the user (**always role `user`** — role claims ignored), mints the app JWT, and
    302s to `…/#/lti-launch?ticket=…` (JWT never in the URL). State cookie, *if present*, must match
    the posted state (else 401); absent → cookie-free path still succeeds.
  - `POST /lti/exchange` — SPA redeems the one-time launch ticket (JSON body) for `{token, role,
    username}`. Consumed on **every** lookup incl. failures, so a retry 401s.
- **`lti/launch_tickets.py` — `LaunchTicketStore`** mirroring `ws_tickets.py`: single-use, TTL ≤60 s,
  consume-pops-first. `set_context_id` added to `LtiRegistrationRepository`. Both stores wired onto
  `app.state` + swept by the existing LTI prune loop.
- **Frontend `LtiLaunchView` (`views/`, new route `lti-launch`).** Full-screen (no sidebar). On mount
  reads `?ticket=` from the hash, **strips it via `history.replaceState` immediately**, POSTs
  `/lti/exchange`, stores token/role/username **+ `mira:auth-source='lti'`**, then `navigate`s by role.
  `getStartup`/the token-validation gate now **skip** this route so a stale token can't bounce it to
  login before the exchange resolves. `parseHash` drops a hash query string so `#/lti-launch?ticket=`
  resolves. `/lti` added to the vite dev proxy.
- **Expired-session UX for passwordless LTI users (review G1/G5).** `lib/auth.ts` records
  `mira:lti-session-expired` (read *before* `clearToken` wipes `auth-source`) on any 401 (`authedFetch`
  / `validateToken`) and on explicit `logout`; `LoginView` shows a "re-open MIRA from your Canvas
  course" notice, cleared on the next successful login (either front door). No auto-redirect loop — a
  tool can't self-initiate an LTI login, so re-clicking the Canvas link is the recovery path.
- **Not weakened:** `require_auth`, the `/ws` Origin allowlist (the iframe's document origin is still
  MIRA's own host, so `/ws` keeps working — no code change), and password login are untouched.
- **Tests.** Backend `test_lti_launch_flow.py` (19: happy path, instructor-role→plain-`user`,
  reuse-same-`sub`, bad-sig/replay/unknown-state/wrong-msg-type/foreign-target-uri/context-403/
  cookie-mismatch/cookie-absent negatives, single-use exchange) + `test_lti_launch_tickets.py` (5).
  Frontend `LtiLaunchView.test.tsx` (6) + `LoginView`/`auth`/`routeUrl` additions. **Full backend
  (1869 passed, 27 skipped) + frontend (1297) suites green.**

## ✅ Canvas LTI 1.3 — Session 02: passwordless JIT user provisioning (always role `user`) (2026-07-16)

Second session (spec: `.scratch/canvas_integration/prompts/02_user_provisioning.md`). Prepares the
**user model** to accept externally-authenticated Canvas users; no launch wiring yet (Session 03).
Everything user-scoped still keys off the integer `users.id`.

- **`user_identities` table (`schema.sql`).** `(id, user_id FK, issuer, subject, created_at)` with
  `UNIQUE(issuer, subject)` + `idx_user_identities_user`. Separate table (not columns on `users`) so
  a single MIRA account can later hold both a password and an LTI identity. Added to `delete_user`'s
  cascade (the introspection test in `test_user_deletion_cascade.py` already enforces this).
- **Passwordless users (`schema.sql`, `repository.py`).** `users.hashed_password` is now nullable.
  New `create_external_user(username, role, preferred_name)` inserts a NULL-hash row (keeps the
  ≥12-char rule intact for `create_user`). `authenticate` treats a NULL/empty hash as "cannot
  password-login" — returns `None` via the constant-time `_DUMMY_HASH` path, never crashes.
- **JIT helper `get_or_create_lti_user(issuer, subject, *, preferred_name)`.** Looks up
  `user_identities`; existing binding returns that user (refreshes `preferred_name`, **never touches
  `role`** — manual manager elevation survives every launch); new binding creates a passwordless
  role-`user` row + identity atomically. No Canvas-role→MIRA-role mapping (decision V4). Synthetic
  collision-free username `lti:{sha256(issuer)[:12]}:{subject}`; human name lives in `preferred_name`.
- **Claim sanitization (review V10).** `sanitize_preferred_name`: strips control/format chars
  (newlines, tabs, NULs), collapses whitespace, caps at 60 chars, empty → `None`. Applied at the JIT
  boundary before the value reaches storage or mentor prompts.
- **Passwordless guard on `POST /auth/change-password` (review G2).** NULL hash → clean **400**
  ("Password login is not enabled for this account"), not a 500 from `verify_password` on `None`.
- **Tests.** New `test_external_user_provisioning.py` (13) + passwordless change-password 400 case.
  Full backend suite green.
- **📋 Session 03 note (cosmetic G6).** Manager user-list / patch API already carry `preferred_name`,
  so the synthetic `lti:…` usernames can be hidden in favor of the display name. A frontend tweak to
  actually *prefer* `preferred_name` in the user-management / stats / export views is deferred to
  Session 03 — no backend change needed here.

## ✅ Canvas LTI 1.3 — Session 01: security foundations (keypair, registrations, JWKS, state store, verifier) (2026-07-16)

First of four sessions adding Canvas LTI 1.3 **SSO-only** (scope in
`.scratch/canvas_integration/`). Backend-only; builds the security plumbing in isolation with
**no** user wiring and **no** usable launch yet (Sessions 02/03 do those). Feature is fully
**dormant** unless a tool key is configured — existing startup is unaffected.

- **Library decision: `pylti1p3`** (added to `pyproject.toml`; pulls in `pyjwt` + `jwcrypto`).
  Session 03 will wrap its `MessageLaunch` in thin FastAPI adapters over a DB-backed, cookie-free
  store. Session 01's standalone verifier is built directly on **PyJWT** (pylti1p3's own JOSE lib)
  for precise control over the review's security knobs. Rationale in `lti/__init__.py`.
- **Config & keypair (`config.py`, `lti/keys.py`, `scripts/generate_lti_keypair.py`).** New optional
  settings: `MIRA_LTI_PRIVATE_KEY`/`_PATH`, `MIRA_LTI_KID`, `MIRA_PUBLIC_BASE_URL`,
  `MIRA_LTI_REGISTRATION_JSON`; `settings.lti_enabled`. `load_public_jwk` derives the public JWK
  (kid/use=sig/alg=RS256) via jwcrypto; `None` when unconfigured, raises only on a broken key.
- **`lti_registrations` table + repo (`storage/schema.sql`, `lti_registration_repository.py`).**
  One row per Canvas deployment; `get_by_issuer_client` / `get_by_issuer`; idempotent env-seeding
  (`ensure_seeded` on the unique issuer+client+deployment triple), mirroring the admin seed.
- **`GET /lti/jwks` (`lti/routes.py`).** Public key set; 404 when dormant. Wired in `server.py`.
- **Cookie-free state/nonce store (`lti/launch_store.py`).** Mirrors `ws_tickets`: single-use, ≤5-min
  TTL, prune loop in lifespan. **Review V2:** hard-capped at 5k entries, evict-oldest on overflow —
  never exceeds the cap under anonymous flood.
- **Token verifier (`lti/verify.py`).** RS256 pinned (defeats `alg:none`/HS256 key-confusion);
  `aud`-array requires matching `azp`; validates iss/aud/exp/iat/nonce/deployment_id. Bounded JWKS
  fetch: TTL cache, one throttled refresh on unknown `kid`, short timeout, size cap, typed error on
  failure (no hang). **Review V11.**
- **URL helper (`lti/urls.py`).** All absolute LTI URLs built from `MIRA_PUBLIC_BASE_URL`, never the
  request Host. **Review V7.**
- **Tests.** 40 new backend tests (repo/seed idempotency, store single-use/TTL/prune/cap, the full
  verifier rejection matrix incl. alg-confusion + aud-array/azp + JWKS-fail, JWKS endpoint +
  forged-Host, URL construction). `.env.example` documents the new vars; no key committed.
- **📋 Next.** Session 02 (passwordless JIT user provisioning) and Session 03 (`/lti/login` +
  `/lti/launch` + ticket exchange + SPA landing).

## ✅ Why-use-MIRA prologue — login-page persuasion demo that chains into the tour (2026-07-15)

New "Why use MIRA?" button on the login page (beside "Take a tour") answering the student objection
"why not just ChatGPT?": a 4-step prologue on the existing tour engine — hedged claim modal with
**placeholder** study citations (grep `REPLACE WITH REAL CITATION`), a generic-chatbot scene where the
DNA-mismatch prompt gets a complete wall-of-text answer landing at once, a reflection modal, and a
mechanism modal whose CTA chains straight into the main tour (which plays the same task as a MIRA
exercise). Secondary "No thanks, exit" CTA on the closing modal.

- **✅ Steps table (`steps.ts`, `TourController.tsx`).** Four prologue steps prepended to `TOUR_STEPS`;
  two entry constants (`TOUR_FIRST_STEP_ID`/`WHY_MIRA_FIRST_STEP_ID`) so `startTour` skips the prologue
  and the new `startWhyMira` (`tourState.ts`) enters at it. Modal steps gain optional `secondaryCta`
  rendered as a `.btn-secondary` that exits the tour.
- **✅ Instant dump (`useTourScript.ts`).** New `peer-message` script event: the whole reply in one
  zero-delay tick (existing sinks; no view API change). `WHY_MIRA_SCRIPT` (`whyMiraScript.ts` +
  `whyMiraGptAnswer.md` via `?raw`) is deliberately not `withHumanPacing`-wrapped: user prompt →
  1.5 s thinking beat → complete answer → 5 s hold so the answer sits uncovered before the
  reflection modal (the hold was a browser-playtest finding).
- **✅ Chatbot scene (`TourChatbotView.tsx`, `styles/why-mira.css`, route `tour-chatbot`).** Chat-only,
  no MIRA chrome ("◆ Assistant — a typical AI chatbot" header, decorative input bar), reuses
  `MessageList`/`useChatHistory`/`useTourScript`, auto-plays (no transport), zero-network.
- **✅ External links (`lib/markdown.ts`).** `renderMarkdown` now gives `http(s)` links
  `target="_blank" rel="noopener noreferrer"` (DOMPurify `ADD_ATTR: ['target']`); `#anchor`/`mira://`
  links unchanged — citation clicks leave the tour tab intact.
- **Verification.** Full suite 1260 green; `tsc` clean; eslint clean on new code (5 pre-existing tour
  errors untouched). Playwright drive of the real dev server: full prologue→tour chain, exit paths,
  reload-resume, browser-Back snap, "Take a tour" prologue skip, zero non-dev-server requests.
- **📋 Next.** Replace placeholder citations; consider an instructor-facing pitch (expert-designed
  courses / teacher steering-wheel argument) as help content or a separate login link.

## ✅ Guided tour — Conversations auto-play on open; Space/Enter advance modals (2026-07-14)

Two playtest follow-ups. Testers found the two tour conversations unintuitive because they opened
paused and had to be manually played/stepped, and asked to page modals from the keyboard.

- **✅ Conversations auto-play (`useTourScript.ts`, `TourPairCodingView.tsx`, `TourMentorView.tsx`).**
  Added an `autoPlay` option to `useTourScript` (default `false`, preserving the hook's paused-on-mount
  contract). When set, the mount-init effect begins animated playback right after applying the first
  beat instead of holding paused. Kept the play kick outside the first-beat guard and idempotent via
  `scheduleNext`'s timer guard, so a StrictMode remount (whose cleanup clears the pending timer)
  reschedules rather than stalling paused. Both conversation views pass `autoPlay: true`; the visitor
  keeps full pause/step/skip control.
- **✅ "Auto-play" → "Play" (`TourPlaybackBar.tsx`).** Renamed the transport's play button and its doc
  comment.
- **✅ Space/Enter advance modals (`TourController.tsx`).** `TourModal` now installs a capture-phase
  `keydown` listener that advances on Enter or Space, with `preventDefault`/`stopPropagation` so it
  fires exactly once — ahead of `TourSpotlight`'s linearity guard and pre-empting the native activation
  of any focused modal button.
- **Verification.** New `useTourScript` tests (auto-plays from the first beat on mount; waits for the
  start gate); updated both view tests to drop the manual play click and assert a later beat streams on
  its own; new `TourController` tests for Enter/Space advance (landing on exactly the next step, not
  double-advancing). `tsc --noEmit` clean; net-new eslint delta zero; full suite green (1261).

## ✅ Guided tour — Diff comparator advances per edit, not pinned to starter (2026-07-13)

Bugfix on the Session-15 Source/Diff toggle. The tour code panel's diff hardcoded
`oldContent={PAIR_STARTER_CODE}`, so both scripted edits (basic loop, then the N-guard fix) diffed
against the empty starter — the final Diff showed the *whole* program instead of just the guard the
student added.

- **✅ Advancing baseline (`TourPairCodingView.tsx`).** Added a `codeBase` diff comparator that freezes
  the previous completed code at the start of each new edit. Detection is at the sink level: a run of
  consecutive `setCode` ticks is the line-by-line typing of one edit; the first `setCode` after any
  other sink activity marks a new edit and snapshots `codeRef.current` as the baseline. `reset()`
  returns it to the starter. Diff now shows starter→basic for the first edit and basic→fixed (just the
  `N` guard) for the second. Notice copy updated "starter code"→"previous version".
- **Verification.** New test asserts the loop body already present in the prior version (`count = 0`)
  renders as *context*, not a `.diff-add` — proving the comparator advanced. `tsc --noEmit` clean; tour
  file green (18); full suite green apart from one pre-existing MentorStandalone flake that passes in
  isolation.

## ✅ Guided tour — Session 15: Exit-button placement, phone playback focus, code Source/Diff toggle (2026-07-13)

Three playtest follow-ups.

- **✅ Exit control no longer overlaps the modal CTA (`TourController.tsx`, `tour.css`).** On tall/narrow
  modals the floating bottom-right "Exit tour" chip sat over the primary CTA. Chosen fix (user picked
  option A): on **modal** steps the Exit control moves *inside* the modal action row (secondary button,
  left, via `.tour-modal-exit { margin-right:auto }`), and the floating chip renders **only** on
  highlight/playback steps that have no modal to host it. The two affordances never share a corner.
- **✅ Phone playback follows the action (`TourPairCodingView.tsx`).** On phones one beat only touches one
  of the stacked panels, so a visitor sitting on Chat saw nothing when a beat only edited the code. The
  script sinks now call a `focusPanel(...)` that switches the active phone panel to match each beat —
  `set-code`→Code, `terminal`→Terminal, chat events→Chat — so "step forward" always reveals what
  changed. No-op on desktop (all panels visible at once).
- **✅ Source/Diff toggle in the tour code panel (`TourPairCodingView.tsx`, `EditableCodePanel.tsx`,
  `DiffView`).** Added an optional `headerActions` slot to `EditableCodePanel`; the tour renders a
  Source/Diff toggle there once the code diverges from the starter (hidden while it's the untouched
  stub). Source (the live editor) stays the default; Diff shows a starter→current line diff. Mode falls
  back to source via the render-time adjust pattern when a step-back returns code to the starter (no
  setState-in-effect added — net-new eslint delta is zero).
- **Verification.** `tsc --noEmit` clean; full suite green (1254, +5); eslint on touched files back to the
  pre-existing baseline count. New tests: exit in-modal vs floating chip; phone focus-follow onto a
  code beat; Source/Diff toggle appearance + switching.

## ✅ Guided tour — Session 14: Phone support (nav drawer, session-view panel toggles) (2026-07-13)

The tour was unusable on phones: after landing on the dashboard, the `goto-practice` step highlighted
the `nav-practice` sidebar entry, but on phones the sidebar is a closed off-canvas drawer and the
hamburger that opens it is inert during the tour (the `TourSpotlight` linearity guard blocks every
click outside the highlighted target). Dead end. The two scripted session views also had no phone
layout, so their panels were cramped and unswitchable.

- **✅ Auto-open the nav drawer for `nav-*` steps (`AppShell.tsx`, `TourController.tsx`).** Exposed the
  active step's `highlight` through the tour context (new `useTourHighlight()`, returns null outside a
  `<TourController>`). On phones, when the highlight is a `nav-*` id, AppShell force-opens the drawer
  (`drawerVisible = drawerOpen || forceNavDrawer`) so the highlighted entry is on-screen and tappable.
  Every other entry and the footer stay guard-blocked, so the visitor still can't stray off the tour.
- **✅ Spotlight re-measures on `transitionend` (`TourSpotlight.tsx`).** A CSS transform (the drawer
  sliding in) moves the target without firing scroll/resize or tripping ResizeObserver, so the ring
  would stick at the off-screen start position. Added a capture-phase `transitionend` listener that
  re-measures once the slide settles, snapping the ring onto the entry.
- **✅ Phone panel toggles in the session views (`TourPairCodingView.tsx`, `TourMentorView.tsx`,
  `tour.css`).** Both now render the same `PanelToggle` the real views use on phones (Chat|Code|Terminal
  and History|Chat) and collapse to a single active panel. The pair-coding view auto-selects the panel
  each interface-highlight step describes (`pair-ui-code`→Code, `pair-ui-terminal`→Terminal,
  `pair-ui-chat`/`exercise-playback`→Chat) so each ring lands on a visible panel; the toggle is marked
  `data-tour-ui` so the guard permits free switching. New `.tour-hidden` utility collapses off-panel
  anchors.
- **Verification.** `tsc --noEmit` clean; full frontend suite green (1249). New tests: AppShell forced
  drawer for nav vs. modal/card/non-phone steps; pair-coding auto-select + manual toggle; mentor
  History|Chat toggle.

## ✅ Guided tour — Session 13: Date "-1 days" fix, run-output timing, typing indicator after tool calls (2026-07-12)

Three follow-up playtest fixes.

- **✅ "-1 days ago" on the current conversation (`demoData.ts`, `ConversationSidebar.tsx`).** Root cause:
  `daysAgoIso` anchored to a fixed wall-clock hour (16:42), which lands in the *future* for a viewer
  earlier in the day / across a timezone boundary — and `relativeDate` (elapsed-ms, timezone-agnostic)
  then floored a negative diff to `-1`. Replaced with `agoIso(days, minutes)` = `Date.now() - offset`,
  so every canned timestamp is strictly in the past regardless of timezone or time of day (active chat
  = 10 min ago → "today"). Also clamped `relativeDate` to `Math.max(0, …)` as a defensive guard against
  real client/server clock skew.
- **✅ Terminal output renders at the student's turn, not the tool call (`scripts.ts`).** Reordered both
  run blocks to `set-code → terminal → user-message → system(run_hidden_tests) → peer`. The student's
  own Run populates the terminal *before* they send, so the output is clearly theirs — not something
  the hidden-test tool call produced. A user message straight after a run now gets the quick `SHARE_MS`
  beat.
- **✅ Typing indicator persists across a tool call (`useChatHistory.ts`, `MessageList.tsx`, both tour
  views).** Added a `pending` flag to system chat entries; `MessageList` keeps the "Waiting for reply"
  indicator up while the latest entry is a pending (tool-use) notice, not just a user message. The tour
  marks all its tool-notice pills pending. Live error/"History cleared" system messages stay
  non-pending, so they still end the wait.
- **Verification.** `tsc --noEmit` + eslint clean on touched files; MessageList/useChatHistory/tour/
  sidebar suites green (76). Pre-existing steps/tourState/finale-copy failures untouched.

## ✅ Guided tour — Session 12: Stepped playback, top pill, never-block scroll, live input, dynamic dates, sidebar sort (2026-07-12)

Third playtest round — eight asks.

- **✅ Scroll is never disabled (`tour.css`, `TourSpotlight.tsx`).** The spotlight blocker bands and the
  modal overlay were `pointer-events: auto`, so a mouse wheel over them (post-exercise chat, My Skills
  under the `skills-intro` modal, mentor chat) hit a non-scrollable overlay and did nothing. Took the
  bands and `.tour-modal-overlay` to `pointer-events: none` (with `.tour-modal` re-enabling its own
  controls); linearity is now enforced solely by the capture-phase click/keydown guard, which a
  physical overlay can't provide for scroll without also eating it.
- **✅ Playback pill moved to the top (`tour.css`).** Pinned the transport to `top: 8px` centred, so it
  sits on the TopBar's title/Leave-Session line instead of overlapping the conversation as it fills the
  chat panel. Compacted the buttons to clear the ~52px bar.
- **✅ Stepped playback with a 5-control transport (`useTourScript.ts` rewrite, new `TourPlaybackBar.tsx`,
  both views).** The engine is now beat-oriented: it applies the first turn on mount then holds paused.
  Controls read `◀ · Auto-play · Pause · Skip to end · ▶`. Forward/back apply/rebuild one whole beat
  (back resets the sinks and instantly replays up to the target — never before the first turn). Added a
  `reset` sink (chat `clear` + starter code + empty terminal). Extracted the duplicated bar into one
  shared component.
- **✅ Chat input shown but inert (`tour.css`).** Swapped `.tour-chat .chat-input-row{display:none}` for
  `pointer-events:none`, so the panel shows the real message box + send button exactly like a live
  exercise but can't be typed into.
- **✅ Callout no longer runs off-screen (`TourSpotlight.tsx`).** The "Click here to continue" label is
  measured and centred under its target, then clamped inside the viewport — fixes the pair-coding
  Leave-Session callout bleeding off the right edge.
- **✅ 2 s beat before a tool-use pill (`scripts.ts`).** `withHumanPacing` now inserts a 2 s pause when a
  `system` (tool-notice) event follows a user turn, so the AI "reads then reaches for a tool" instead
  of snapping the pill in instantly.
- **✅ Tour conversation dates are relative to the tour day (`demoData.ts`).** `daysAgoIso` anchors the
  canned mentor history to now: the active "Comparing DNA sequences" chat is today, the others 2/5/8
  days back — no more frozen "20 days ago".
- **✅ Sidebar newest-first + starred filter (`ConversationSidebar.tsx`, `mentor-standalone.css`).**
  Replaced starred-pinning with a pure newest-first order (by `last_message_at ?? created_at`) plus a
  "★ Starred only" checkbox (shown only when a starred conversation exists) that filters the list,
  still newest-first. Applies to the real mentor view and the tour alike.
- **Verification.** `tsc --noEmit` clean; new/updated suites green (useTourScript 8, pair 10, mentor 6,
  sidebar 14). Pre-existing failures from the uncommitted `steps.ts`/`tourState.ts`/finale-copy
  iteration remain (stale wording assertions) — untouched, not from this work. Wants an in-browser look
  for the stepping UX and scroll behaviour.

## ✅ Guided tour — Session 11: Transparent overlay, chat-stick scroll, human pacing, terminal prompt (2026-07-10)

Second round of playtest polish (four asks).

- **✅ Interface fully visible during descriptions (`tour.css`).** The real culprit for the still-dark
  interface steps was `.tour-modal-overlay` inheriting `.modal-overlay`'s `rgba(0,0,0,0.6)` backdrop —
  so *every* modal step dimmed the whole screen regardless of the (already-transparent) spotlight
  bands. Dropped that dim to `transparent` and gave `.tour-modal` a strong `box-shadow` for
  separation. Also took `.tour-blocker--full` to fully transparent. Now the app is visible without
  obstruction whenever it's being described.
- **✅ Final bubble no longer clipped (`MessageList.tsx`, `ChatPanel.tsx`, both tour views).** Added an
  opt-in `stickToBottom` prop: in the auto-playing tour the newest content is pinned to the bottom as
  it grows (chat-style), so the last bubble's bottom + the list padding stay in view instead of being
  cut off below the fold. Off by default — live sessions keep their read-from-top (`block:'start'`)
  behavior. Both tour ChatPanels pass `stickToBottom`.
- **✅ Length-aware conversation pacing (`scripts.ts`).** Replaced the flat ~2.6 s inter-turn pauses
  with a `withHumanPacing` post-processor over a bare content timeline: a student turn waits to *read*
  the partner's last message + *type* its own reply (`REACT + 10 ms/char read + 14 ms/char type`,
  clamped 2.5–7 s); AI turns get a short fixed think (streaming carries the rest); runs and code-shares
  get their own beats. `useTourScript` is untouched, so its tests are unaffected. (Chose length-aware
  over a fixed 5 s interval — see reasoning in the reply.)
- **✅ Terminal shows a shell prompt (`scripts.ts`).** Each run now echoes `$ python submission.py`
  before its output, via a `{stream:'stdin'}` line (TerminalLine already renders `stdin` with the
  `$ ` prompt), so it reads like a real terminal session.
- **Verification.** Full frontend suite **1226/1226** green; `tsc --noEmit` clean. Visual pacing /
  scroll / overlay still want an in-browser look.

## ✅ Guided tour — Session 10: Fix mentor-chat hang + lighten spotlight darkening (2026-07-10)

Two playtest fixes.

- **✅ Mentor demo hang (`useTourScript.ts`, `useTourScript.test.ts`).** The mentor-chat playback
  started with the default `start: true`, so it kicked off on mount — where it hit a StrictMode race:
  the separate unmount-cleanup effect tore down the first scheduled timer during the mount → unmount →
  remount probe, and the start effect's `startedRef` one-way latch made the remount skip rescheduling.
  Result: `playing` stayed true but nothing was queued, so the demo hung until a manual pause/resume
  re-armed the cursor (exactly the reported symptom). Fix: dropped `startedRef` and folded
  `clearPending` into the start effect's own cleanup so the probe's remount reschedules the timer it
  tore down. `scheduleNext()` is idempotent and `cursorRef` persists, so ticks are never duplicated.
  Pair-coding was immune because it mounts with `start: false` and flips true later (a dep change, not
  a mount). New regression test renders the hook under `<StrictMode>`.
- **✅ Spotlight too dark (`tour.css`).** Highlight steps (interface intros + the "Leave session"
  button) darkened everything but the cutout at 55% black, hiding the app being described. The four
  cutout bands are now `transparent` — the glow ring alone draws the eye and nothing else on screen
  changes — while keeping `pointer-events: auto` for click-linearity. The modal-only full blocker was
  lightened 0.55 → 0.35 so the interface reads through.
- **Verification.** Full frontend suite **1226/1226** green; `tsc --noEmit` clean.

## ✅ Guided tour — Session 09: Playtest fixes (spotlight overflow, pacing, narrative reframe) (2026-07-10)

Fixes from a human playtest. Reworked the tour's story so it no longer implies MIRA leaves mistakes
unfixed, slowed the pair-coding session down, fixed the off-screen spotlight, and made the My Skills
step actually show what it points at.

- **✅ Spotlight overflow (`TourSpotlight.tsx`, `steps.test.ts`).** The glow ring and "Click here to
  continue" callout no longer bleed past the viewport's left edge for near-edge targets (sidebar nav
  buttons): the cutout still traces the true target, but the ring/callout are clamped inside the
  viewport (`EDGE` margin). Targets are also `scrollIntoView({block:'nearest'})`'d before measuring so
  a below-the-fold objective card is brought into view.
- **✅ Pair-coding pacing + interface intro (`steps.ts`, `TourPairCodingView.tsx`, `useTourScript.ts`,
  `TourController.tsx`, `tour.css`).** Before the chat starts, three new modal+highlight steps
  (`pair-ui-code` / `pair-ui-terminal` / `pair-ui-chat`) describe the editor, output panel, and
  partner one at a time. The conversation is **gated** until the `exercise-playback` step: `useTourScript`
  gained a `start` option, `TourController` now exposes `stepId`, and the view holds playback (and hides
  the Pause/Skip bar) until active — so the script no longer runs behind the intro modals. New
  `data-tour-id` anchors (`pair-code/terminal/chat`) via layout-neutral `.tour-anchor` wrappers.
- **✅ Script reorder + completion (`scripts.ts`).** The partner now opens by **restating the task**,
  the student proposes an approach, the partner agrees, and *only then* does the code populate. The
  student then **adds an `if` guard that skips `N` and finishes the exercise** (tests pass) — MIRA no
  longer leaves the bug unresolved. A 5 s hold on the completed session precedes the leave prompt.
- **✅ Narrative reframe → "shown with help" (`steps.ts`, `demoData.ts`, `scripts.ts`).** Since the fix
  came with the partner's nudge, the assessment caps the ambiguous-base criterion at **In progress —
  shown with help** (`partial` + `pending_unassisted`, a real MIRA concept), replacing the old "open
  misconception". The `assessment-explainer`, `skills-intro`, and `mentor-intro` modals were reworded
  to match. The mentor chat reframed: student asks *why N isn't a different base* (no "ran out of time"
  — MIRA has no timers), mentor explains the concept and builds a **solo** practice exercise to lock it
  in.
- **✅ My Skills visibility (`ObjectivesView.tsx`, `ObjectivesView.tour.test.tsx`).** During the tour
  every module/criterion is force-expanded, and each objective card carries a `data-tour-id`; the
  `skills-intro` step spotlights `objective-ambiguous-bases` so the "shown with help" hint is actually
  on screen.
- **Verification.** Full frontend suite **1225/1225** green; `tsc --noEmit` clean. In-browser
  walkthrough still recommended (visual pacing/overlay).
- **Tour copy lives in:** modal text → `frontend/src/tour/steps.ts`; chat/code/terminal scripts →
  `frontend/src/tour/scripts.ts`; My Skills data → `frontend/src/tour/demoData.ts`.

## ✅ Guided tour — Session 08: Finale, reload-resume, and end-to-end verification (2026-07-10)

Final polish once all 18 steps and both animated views exist (sessions 01–07). This session hardens
the finale branching, the mid-tour reload-resume, and the Back-button snap-back with fresh tests,
and runs the whole-feature verification (design §8).

- **✅ Finale modal (design §3).** Confirmed the `finale` step branches on `getToken()`:
  `TourController` renders `finaleBody(getToken() !== null)` — logged-out → "Log in or sign up to
  get started", logged-in replay → "You're all set". `endTour()` routes to `user-home` with a token
  else `login`, matching the CTA. Copy is intent-equivalent to the design sketch and voice-consistent
  with the rest of `steps.ts`; left as-is (pure copy, no change needed).
- **✅ Reload-resume test (`App.test.tsx`).** The existing tour-mode test only covered `welcome-dashboard`
  (which resumes at `user-home`, indistinguishable from the default home). Added a test that a
  **mid-tour** step (`practice-intro`) resumes at *that step's* anchor route (`practice`) with **no
  token**, does **not** render login, and does **not** call `validateToken` (`/auth/me`) — the
  zero-network resume guarantee (design §7). Asserts via the resumed history `miraRoute` + the
  practice-intro modal.
- **✅ Finale auth-branch test (`TourController.test.tsx`).** Two tests pinning the logged-out vs
  logged-in finale copy through the controller (not just the `finaleBody` unit), since the branch is
  controller behavior.
- **✅ Snap-back / linearity already covered.** `TourController.test.tsx` covers route-advance,
  unexpected-route snap-back to the anchor, the highlight linearity guard, and the exit chip; no
  gaps surfaced. The persistent Exit chip renders on every step type (modal, highlight, playback).
- **Verification.** Full frontend suite **1222/1222** green (+3 new); `npm run build` typechecks and
  bundles clean (tour views code-split: `TourController` 15.6 kB, both views ~1.3 kB each, lazy).
- **⚠️ In-browser manual walkthrough — pending a human.** The design §8 backend-stopped click-through
  (walk all 18 steps, confirm only highlighted elements clickable, both playbacks animate with
  Pause/Skip, network tab shows **zero** requests, finale exits to `login`; then logged-in "Replay
  tour" restores the real dashboard) requires a real browser + devtools and was **not** performed in
  this non-interactive environment. Each claim it checks is covered by automated tests
  (zero-network: `App.test` no-`/auth/me` + `demoData.test` fetch short-circuit; playback Pause/Skip:
  `TourPairCodingView.test`/`TourMentorView.test`; linearity + snap-back + finale routing:
  `TourController.test`), but the true end-to-end browser pass should still be run by a person before
  release.

## ✅ Guided tour — Session 07: `TourMentorView` + `MENTOR_SCRIPT` (2026-07-10)

Replaced the session-02 mentor placeholder with the real animated mentor chat. Recomposes the
*presentational* parts of `MentorStandaloneView` — canned `ConversationSidebar` + solo `ChatPanel`
(input hidden) under a Leave-only `TopBar` — driven by `useTourScript`. Mounts **no** WebSocket and
makes **no** fetches, so the zero-network guarantee (design §7) holds. Closes the loop the
pair-coding exercise opened.

- **✅ `frontend/src/tour/scripts.ts`.** Added `MENTOR_SCRIPT: ScriptEvent[]` encoding design §4's
  mentor beats: greeting `peer-stream` → student review-request `user-message` → `system` pill
  (**verbatim** `list_student_exercises` `TOOL_NOTICES` copy) → grounded `peer-stream` naming the
  ambiguous-base (`N`) gap with a Socratic diagnostic question → student `user-message` revealing the
  misconception → mentor `peer-stream` naming the fix + offering practice → `system` pill (**verbatim**
  `create_exercise` copy) → `peer-stream` posting the clickable `[Practice: handling unknown bases]
  (#/exercise/501)` link. Exports `LIST_STUDENT_EXERCISES_NOTICE`, `CREATE_EXERCISE_NOTICE`,
  `MENTOR_PRACTICE_EXERCISE_ID` (501 — matches the canned profile's targeting exercise in `demoData.ts`).
- **✅ New `frontend/src/tour/TourMentorView.tsx`.** One `useChatHistory('Mentor')` driven by
  `useTourScript(MENTOR_SCRIPT)`; renders `TOUR_CONVERSATIONS` in `ConversationSidebar` (no-op
  callbacks), a solo `tour-chat` `ChatPanel` with no-op `onSend` + no-op `onExerciseLaunch` (the
  latter intercepts the practice link's click so it stays inert/decorative), and the floating
  **Pause / Skip-to-end** bar. Calls `useTour().advance()` from the script's `onDone`. `App.tsx`
  already lazy-imports this path, so no App edit was needed.
- **Verification.** New `TourMentorView.test.tsx` (6 tests, `vi.useFakeTimers()`): canned sidebar
  titles render; playback shows both tool-notice pills byte-for-byte; the `create_exercise` link
  renders with the right href and clicking it neither changes the hash nor navigates; Pause halts +
  Skip flushes the full transcript; `advance()` fires exactly once on completion; chat input hidden
  (injected the `.tour-chat` rule so `toBeVisible()` reflects the real mechanism). Full suite
  **1219/1219** green; `npm run build` typechecks/bundles clean.

## ✅ Guided tour — Session 06: `TourPairCodingView` + `PAIR_CODING_SCRIPT` (2026-07-10)

Replaced the session-02 pair-coding placeholder with the real animated exercise. Recomposes the
*presentational* panels of `PairCodingView` — read-only `EditableCodePanel`, `TerminalPanel`,
solo `ChatPanel` (input hidden) under a Leave-only `TopBar` — driven by `useTourScript`. Mounts
**no** WebSocket and makes **no** fetches, so the zero-network guarantee (design §7) holds.

- **✅ New `frontend/src/tour/scripts.ts`.** `PAIR_CODING_SCRIPT: ScriptEvent[]` encoding design §4's
  four beats of the DNA mismatch-counting driver exercise: (1) `set-code` types out a correct
  *basic* comparison loop + a `[CODE CHANGE]` `user-message`; (2) a `terminal` Run showing the
  student's own stdout `Mismatches: 2` on a no-N case (no test harness on Run); (3) a `system` pill
  with the **verbatim** `run_hidden_tests` `TOOL_NOTICES` copy, then a `peer-stream` **behavioural**
  leading question about unknown bases — never "tests failed"/assertion leakage (§5 fidelity); (4) a
  tentative, incomplete `user-message` leaving N-handling unresolved (session ends in progress,
  seeding the mentor chat + profile misconception). Exports `PAIR_STARTER_CODE` + `RUN_HIDDEN_TESTS_NOTICE`.
- **✅ New `frontend/src/tour/TourPairCodingView.tsx`.** Wires one `useChatHistory` + `setCode`/
  `setTermLines` into `useTourScript(PAIR_CODING_SCRIPT)`; read-only editor, `tour-chat` chat with a
  no-op `onSend`, floating **Pause / Skip-to-end** bar (`.tour-playback-bar`, now fixed-positioned
  in tour.css). Calls `useTour().advance()` from the script's `onDone`. `App.tsx` already lazy-imports
  this path, so the route now resolves to the real view with no App edit.
- **Verification.** New `TourPairCodingView.test.tsx` (6 tests, `vi.useFakeTimers()`, CodeMirror
  queried by role like `PairCodingView.test.tsx`): playback fills editor→terminal→chat in order; the
  `run_hidden_tests` pill renders byte-for-byte; the AI line is a question with no "tests failed"/
  "assert" leakage; Pause halts + Skip flushes the full transcript; `advance()` fires exactly once
  on completion; chat input hidden (injected the `.tour-chat` rule so `toBeVisible()` reflects the
  real mechanism). Updated the App remap test's stale placeholder `data-testid` selector to the real
  editor. Full suite **1213/1213** green; `npm run build` typechecks/bundles clean (view lazy-chunks
  at 4.5 kB).

## ✅ Guided tour — Session 05: `useTourScript` playback hook (2026-07-10)

The reusable playback engine both animated tour conversations (pair-coding 06, mentor 07) will
share. Builds only the hook + tests — no view consumes it yet.

- **✅ New `frontend/src/tour/useTourScript.ts`.** Exports the `ScriptEvent` union (design §6:
  `user-message`, `peer-stream`, `system`, `set-code`, `terminal`, `pause`) and a view-agnostic
  `TourScriptSinks` (the `useChatHistory` mutators plus optional `setCode`/`setTermLines` and an
  `onDone`). On mount it **compiles** the timeline once into a flat `{delay, apply}[]`: `peer-stream`
  → 3-word `appendPeerDelta` chunks (~60ms, spacing preserved so deltas concatenate verbatim) +
  `endPeerStream`; `set-code` → per-line prefix `setCode`; `terminal` → per-line `setTermLines`
  appends; `user-message`/`system` → single mutator; `pause` → empty tick. A chained-`setTimeout`
  cursor walks the ticks. Returns `{playing, done, pause(), resume(), skipToEnd()}`: **pause** clears
  the pending timer (cursor unmoved → resume reschedules from it); **skipToEnd** synchronously
  applies all remaining ticks with no timers, sets `done`, fires `onDone` once; **unmount** clears
  the pending timer in the effect teardown (no post-unmount updates / act warnings). Latest sinks
  read via a ref so the compiled timeline never rebuilds.
- **Verification.** New `useTourScript.test.ts` (5 tests, `vi.useFakeTimers()`, intermediate-state
  assertions per root CLAUDE.md): user-message → typing gap → growing streamed bubble ending in
  `endPeerStream`; `system` verbatim copy; `pause()` freeze + `resume()` from same cursor;
  `skipToEnd()` full transcript/terminal/code + single `onDone`; unmount clears timers. Hook suite
  green; `npm run build` typechecks/bundles clean. Full suite 1206/1207 — the one miss is a
  pre-existing full-suite-concurrency flake in `MentorStandaloneView.test.tsx` (`conv_id` timing),
  passes in isolation and is unrelated to this new, as-yet-unimported hook.

## ✅ Guided tour — Session 04: `TourController`, `TourSpotlight`, full `steps.ts`, `tour.css` (2026-07-10)

The overlay engine that drives the tour's modal + highlight steps. With this the whole shell
portion of the tour runs end to end (welcome → sidebar/card highlights → assessment explainer →
My Skills → informational modals), using the routes (02), canned data (03), and flag/entry points
(01). The two animated session views stay placeholders until 06/07; their `exercise-playback` /
`mentor-playback` steps are the natural handoff points (no overlay is drawn over them).

- **✅ `steps.ts` — full `TOUR_STEPS`.** Added `TourStep`/`Advance` types and the 17-step table
  (design §3) with markdown modal copy and `data-tour-id` highlights. `Advance` is
  `modal-close | route | playback`; every `{on:'route'}` step's target equals the *next* step's
  route (enforced by test). Added `routeForStep(stepId)` for the reload-resume map and
  `finaleBody(hasToken)` for the login vs. logged-in finale branch. `remapRouteForTour` kept.
- **✅ New `TourController.tsx`.** Holds the current step in state (seeded from `getTourStepId()`),
  renders its modal (`.modal-overlay`/`.modal` + `useBackdropClose`, body via `renderMarkdown`)
  and/or the spotlight, plus a persistent "Exit tour" chip. `TourContext` exposes
  `advance()`/`exitTour()` (`useTour()` for the future playback views to call on completion).
  `advance()` persists + moves to the next step (or `endTour()` at the finale). A `useEffect([route])`
  advances `{on:'route'}` steps when the route matches and **snap-backs** (`navigate(step.route)`)
  on any off-script route (browser Back). **Playback steps draw no overlay** so the session view's
  own Pause/Skip stay clickable.
- **✅ New `TourSpotlight.tsx`.** Polls `[data-tour-id]` at 200ms (targets mount after canned
  fetches resolve), measures the rect, renders four fixed blocker bands around a cutout + a
  `pointer-events:none` glow ring + a callout. Re-measures on resize / capture-phase scroll /
  `ResizeObserver` (guarded — jsdom lacks it). A capture-phase **click + keydown guard** enforces
  linearity: only the highlighted target or elements inside `[data-tour-ui]` can be
  activated. No-highlight (modal) steps render one full-viewport blocker beneath the modal.
- **✅ New `tour.css`** (imported in `index.css`). Blockers/ring/callout, exit chip, tour-modal
  layering (blockers z-2000 < modal z-2100 < chip z-2200), and the reserved playback bar +
  `.tour-chat .chat-input-row{display:none}` for 06/07. All tokens from `tokens.css`.
- **✅ `App.tsx`.** `getStartup()` now resumes at `routeForStep(getTourStepId())` (was interim
  fixed `user-home`); the rendered shell is wrapped in `<TourController route={route}>` when
  `isTourActive()`.
- **Verification.** New `TourController.test.tsx` (modal render + CTA advance/persist, outside-click
  blocked while the target fires, route-prop advance, unexpected-route snap-back, exit chip clears
  the flag + navigates) and extended `steps.test.ts` (table invariants, `routeForStep`,
  `finaleBody`). Updated the session-02 `App.test.tsx` remap test to sit at the realistic `goto-pair`
  step (the controller now correctly snap-backs a step-jumping navigation). Full suite green (1202);
  `npm run build` clean.

## ✅ Guided tour — Session 03: demo data + `authedFetch` seam + `ObjectivesView` conversion (2026-07-10)

Builds the single fetch seam that lets the reused real views render canned data with zero backend
calls during the tour (design §4/§5/§7), and moves My Skills onto that seam.

- **✅ New `frontend/src/tour/demoData.ts`.** Typed canned constants — `TOUR_STATS` (`/me/stats`),
  `TOUR_BANNER` (`/banner`, empty), `TOUR_EXERCISE_COUNTS` (`/exercises/counts`, all cards active),
  `TOUR_OBJECTIVES` (full `ObjectivesResponse`), `TOUR_CONVERSATIONS` (4 mentor titles for session
  07). `TOUR_OBJECTIVES` encodes the assessment story: a fully **mastered** objective, an
  in-progress one with **mastered+partial+not_observed** criteria, and an open **misconception** on
  the DNA ambiguous-base criterion with a targeting exercise. `optout_enabled:false` so the
  read-only tour view issues no (unmapped) optout call. `resolveTourFetch(input)` keys on the URL
  pathname → 200 JSON for mapped paths, synthetic 404 otherwise. Types imported **type-only** from
  the real views/lib so shapes can't drift and `auth.ts`→`demoData.ts` has no runtime import cycle.
- **✅ `auth.ts` seam.** Top of `authedFetch`: `if (isTourActive()) return resolveTourFetch(input);`
  before any network call.
- **✅ `ObjectivesView.tsx`.** Converted the `/me/objectives` load and both optout calls from raw
  `fetch`+`authHeaders` to `authedFetch`; relaxed the two `getToken()` gates to
  `getToken() || isTourActive()`; exported the response types for `demoData.ts` to type against.
- **Verification.** New tests: `demoData.test.ts` (each mapped path → 200 JSON matching the
  constant, unknown → 404, story assertions), `auth.test.ts` (+3: tour short-circuit with zero
  `fetch` calls, synthetic 404, normal network when untouring), `ObjectivesView.tour.test.tsx`
  (renders the canned profile tokenless with the tour flag, zero `fetch`). Existing
  `ObjectivesView.test.tsx` updated (auth mock gains an `authedFetch` passthrough) — authenticated
  behavior unchanged. Full suite green (1187); `npm run build` clean.

## 🔄 Guided tour — Session 02: `tour-*` routes, route remapping, App wiring (2026-07-10)

Adds the two tour session routes, the navigation remap, and the App plumbing so starting the tour
and clicking the (future-highlighted) pair-coding / mentor cards lands on purpose-built tour views
instead of the raw fetch/socket-heavy ones. Real tour views arrive in sessions 06/07; this session
ships identifiable placeholders.

- **✅ Routes.** `navigate.ts` `AppRoute` gains `'tour-pair-coding' | 'tour-mentor'`; `routeUrl.ts`
  gets matching `SEGMENT_BY_ROUTE` entries (round-trip through `parseHash`/`routeToHash`) and a
  deep-link fallback → `login` (a cold URL into a tour route has no tour context).
- **✅ New `frontend/src/tour/steps.ts`.** Minimal for now: `remapRouteForTour(parsed)` maps
  `exercise-list`/`kind:'pair_coding'` → `tour-pair-coding` and `mentor-standalone` → `tour-mentor`;
  everything else unchanged. Full `TOUR_STEPS` table lands in session 04.
- **✅ Placeholder views.** `TourPairCodingView` / `TourMentorView` — UI-only stubs (labelled div,
  `data-testid`), no fetch/socket, preserving the zero-network guarantee.
- **✅ `App.tsx` wiring.** Both routes added to `FULL_SCREEN`; lazy-loaded `renderRoute` cases (own
  bundle chunks, like `ReportingView`); `handleNavigate` applies `remapRouteForTour(next)` when
  `isTourActive()`; `getStartup()` resumes a mid-tour reload on the dashboard (INTERIM — session 04
  swaps in `routeForStep`) and the `validating`/`validateToken` gate is skipped when the flag is set,
  so a tokenless mid-tour reload doesn't bounce to login.
- **Verification.** New/updated tests: `steps.test.ts` (remap mappings), `routeUrl.test.ts` (new
  segments + login fallback), `App.test.tsx` (tour-active navigate → tour placeholder, and no
  `/auth/me` on tour startup). Full frontend suite green (1171); `npm run build` clean, tour views
  split into their own chunks.

## 🔄 Guided tour — Session 01: state, entry points, `data-tour-id` hooks (2026-07-10)

Foundation for the scripted client-side product tour (design in `.scratch/guided_tour/design.md`).
This session only: the tour-mode flag, the two entry points, and the `data-tour-id` targets later
sessions highlight. No overlay/scripted views yet — "Take a tour" sets the flag and lands on the
student dashboard with nothing tour-specific rendered.

- **✅ New `frontend/src/tour/tourState.ts`.** `mira:tour` sessionStorage flag storing
  `{ stepId }`; `isTourActive` / `getTourStepId` / `setTourStepId`; `startTour()` (sets first step
  `welcome-dashboard`, `navigate('user-home')`); `endTour()` (clears flag, routes to `user-home`
  with a token else `login`). Never reads/writes `mira:token`/`mira:role`/`mira:username`, so a
  logged-in replay is auth-safe. Full lifecycle tests in `tourState.test.ts`.
- **✅ Entry points.** `LoginView` gains a secondary "Take a tour" button → `startTour()`
  (`btn-secondary` + a `.login-tour` margin, no new tokens). `AppShell` gains a "Replay tour"
  footer button shown only for a student not already touring (`!managerMode && !isTourActive()`).
- **✅ Manager-in-tour rule.** `managerMode = role==='manager' && !impersonating && !isTourActive()`
  so a manager replaying the tour sees the **student** sidebar.
- **✅ `data-tour-id` hooks.** `nav-${section.id}` on each sidebar section button;
  `card-${slugify(label)}` on `SectionLandingView` cards; `topbar-leave` on the TopBar Leave button.
  Confirmed the target labels slugify to `card-pair-coding`, `card-mentor-chat`, `card-my-skills`
  (no mismatch). Cosmetic `data-tour-id` additions untested per the prompt beyond AppShell coverage.
- **Verification.** New/updated tests: `tourState`, `LoginView` (tour button), `AppShell` (replay
  visibility per role/tour state, `data-tour-id`s, manager-in-tour → student sidebar). Full
  frontend suite green (one unrelated MentorModal timeout under full-suite load, passes isolated);
  `npm run build` typecheck/bundle clean.

## ✅ Section-first navigation + dashboard home (2026-07-08)

Reworking navigation so **home stops mirroring the sidebar** and the card affordances lost in
the sidebar refactor (descriptions + exercise-availability greying) return. Sidebar is now
**section-first**; each multi-item section opens a card-grid landing page; single-item sections
link direct; home becomes a dashboard.

- **✅ Phase 1 — nav restructure.** `appShellNav.ts` rewritten from `NavGroup`/`STUDENT_NAV` to
  a richer `NavSection` model (`STUDENT_SECTIONS` / `MANAGER_SECTIONS`) that is the single source
  of truth for both the sidebar and the new landing pages, so the two can't drift. New generic
  `views/SectionLandingView.tsx` renders a section's card grid (title + `description`, with
  Practice cards greying via the extracted shared `lib/exerciseCounts.ts`). New landing routes
  (`practice`, `my-progress`, `account`, `content`, `people-progress`, `system`) added to the
  `AppRoute` union, `routeUrl.ts`, `App.tsx` `renderRoute`, and the `MANAGER_ONLY` guard.
  `AppShell` now renders section entries only (single-item Account → direct Settings link);
  active state via `memberRoutes`. `UserHomeView` / `ManagerHomeView` slimmed to a dashboard
  placeholder (real panels land in Phases 2–3).
- **Tests + verification.** New tests: `exerciseCounts`, `appShellNav` helpers,
  `SectionLandingView` (cards/descriptions/availability/nav). Rewrote `AppShell`, home-view, and
  `App` integration tests for section-first behavior. Frontend **1137 passed**, typecheck + prod
  build clean.
- **✅ Phase 2 — student dashboard + `GET /me/stats`.** New backend route aggregates
  completed-vs-available exercises (reusing a shared `exercise/state_aggregation.py` extracted
  from `exercise/routes.py`, so "finished" means the same on the dashboard and the exercise
  list) and mastered-vs-total objectives (from the same `get_student_objectives_view` the "My
  Skills" page uses, opted-out excluded). `UserHomeView` now renders progress + skills meter
  panels (each links to Practice / My Skills) and a quick-actions row, from `styles/dashboard.css`.
  Backend tests: `test_my_stats_route.py` (route + pure `summarize_objective_mastery`); the
  sync helper recreates the event loop defensively (an earlier suite file calls `asyncio.run`,
  which nulls it — see [[feedback_asyncio_run_route_tests]]). Frontend home-view tests updated.
- **✅ Phase 3 — manager dashboard + `/manager/stats/today`.** New endpoint returns current-UTC-day
  counts: distinct active students, visible messages, and exercises finished (DISTINCT
  user:exercise). `ManagerHomeView` now renders four panels — **In session now** (from
  `/manager/stats/live`, links to Reporting), **Today** (the new endpoint), **Class totals**
  (students / sessions / messages derived from `/manager/stats/summary`, links to Reporting), and
  **Quick actions** (Content / People & Progress / Reporting). Backend test
  `test_manager_stats_today.py`; frontend `ManagerHomeView.test.tsx` rewritten for the panels.
- **Deferred (needs design input, not built):** the **course-context** panel (active module +
  exercise/objective counts) and the class **mastery snapshot** were left out of the manager
  dashboard — both hinge on an "active module" selection with real UX latitude (which module is
  current, per-run vs per-module scope), and a true **distinct online-users** count would need
  `user_id` plumbed into `ConnectionManager` (conv_ids don't encode users). "In session now"
  approximates online via `/live` active conversations. These are good follow-ups once the
  module-selection UX is decided.

## ✅ Persistent sidebar app-shell navigation (2026-07-08)

Replaced the two flat card-grid home pages (each ~10 uniform tiles mixing unrelated
concerns) with a persistent left **sidebar app-shell** that groups navigation by purpose and
gives every page a consistent way back — retiring the inconsistent per-page "Back"/"Home"
buttons.

- **`components/AppShell.tsx` + `appShellNav.ts`.** The shell wraps every route except the
  `FULL_SCREEN` set in `App.tsx` (login + live WebSocket sessions: the four exercise kinds,
  test-out, mentor chat, code playground — these stay immersive with their own `TopBar`
  Leave-Session flow). Nav config is pure data: `STUDENT_NAV` (Practice / My Progress /
  Account) and `MANAGER_NAV` (Content / People & Progress / System / Account). Contents switch
  on role + the `mira:impersonating` flag; active link highlighting via per-link `isActive`
  (the four `exercise-list` links match on their `kind` state; TA Office Hours also lights on
  `persona-select`). Footer holds Log out, plus the notification bell and View-as-User in
  manager mode.
- **Header chrome consolidated into the shell.** Both home views lost their `<header>`
  (logout, bell, View-as-User) and the duplicated impersonation banner; `ManagerBanner` now
  renders in the shell on every student page a manager impersonates on and clears the flag on
  return (was a latent bug). Home views are now plain card dashboards.
- **Per-page back buttons removed** from 13 views; `ObjectivesView` and `ExerciseHistoryView`
  swapped their MIRA `TopBar` for an in-body `.view-title-row` keeping the HelpButton / star
  filter / student picker. `reporting.css` root switched `100vh/100dvh` → `flex:1` to fit the
  content pane.
- **Tests + verification.** New `AppShell.test.tsx` and `IssueNotificationBell.test.tsx`;
  updated App/home/settings/help/manager view tests. Frontend **1129 passed**, typecheck +
  build clean. Drove the running app under headless Chromium (Playwright): manager groups +
  footer, active highlighting, no back buttons, Reporting fits without horizontal scroll,
  View-as-User → student nav + banner, Return clears the flag, code-playground renders
  full-screen (no shell), and the ≤700px hamburger drawer opens.

## ✅ Manager Code Playground (2026-07-08)

A manager-only scratch runner: a pair-coding-style editor + terminal with **no chat and no
LLM**, so managers can confirm the Docker execution environment works and experiment freely.
Code runs in the same sandboxed container pool as every other MIRA code execution.

- **New `playground` conversation kind.** `kind_for_conv_id` maps the `playground-` prefix;
  `POST /conversations` accepts `kind: "playground"`; the run_code frame gate in `ws/handler.py`
  allows it. No persona/handler is registered (the playground never chats), and `on_run_code`
  already falls through to `_handle_code_emission` with no exercise bound — so execution reuses
  the existing run_code → `terminal_output` path unchanged.
- **Manager-gated at the socket.** `ws/routes.py` closes (4003) any `playground-*` frame from a
  non-manager, mirroring the existing `manager-assistant` guard.
- **Frontend `CodePlaygroundView`** — resolves one persisted playground conv_id per manager
  (`getOrCreatePlaygroundConvId`), a language dropdown (Python/Bash — the runner's two
  interpreters), Run button, `EditableCodePanel`, and a resizable `TerminalPanel`. Reached from
  a new "Code Playground" card on the manager home; route is manager-only + deep-link guarded.
- **Tests.** Backend: `test_playground.py` (kind mapping, run-without-exercise, join snapshot),
  plus run_code-gate and conversation-create cases. Frontend: `CodePlaygroundView.test.tsx`
  (join, run_code carries language+code, terminal render, empty-guard). Backend + frontend
  suites green; typecheck clean.

## ✅ Code-input fields in the exercise form use a real code editor (2026-07-08)

Every code-taking field in `ExerciseConfigView` is now a CodeMirror editor instead of a plain
`<textarea>`, giving syntax highlighting, auto-indentation, and line numbers. Fields switched:
starter/broken code, sandbox setup script (`before_script`), hidden tests, the hidden-tests
debug candidate solution, and each Predict & Run snippet's code. Prose fields (description,
manager prompt, broken-code answer key, task framing, completion criteria) stay as textareas.

- **New `components/code/CodeField.tsx`** — a lean CodeMirror form input (highlighting,
  auto-indent, line numbers, 32k-char cap, line wrapping, `aria-label` for accessible naming),
  without `EditableCodePanel`'s live-session chrome (nav bar, "Code" header, read-only notice).
- **Extracted `components/code/codeSetup.ts`** (`miraTheme` + `langExtension`) so the live
  editor and the form field render identically; `EditableCodePanel` now imports it.
- **Language wiring**: code/hidden-tests/candidate follow `starter_code_language`; the sandbox
  setup script is always `bash`; each snippet follows its own `language`.
- **CSS**: `.code-field` styled to sit in the form like a textarea (border, focus ring,
  scrolls past ~24rem).
- **Tests**: new `CodeField.test.tsx`; `ExerciseConfigView` tests drive the editors via a
  `setCodeField`/`readCodeField` CodeMirror-dispatch helper (with ResizeObserver/RAF stubs)
  instead of `user.type`/`fireEvent.change`, which don't drive contenteditable. Frontend
  **1108 passed**; typecheck, lint, and build clean.

## ✅ Course Sections: group modules within a run (2026-07-08)

Added a **Section** layer between `course_run` and `course_module` — a named, ordered group
of modules (e.g. "Bash", "Python") within one semester/run. Solves two needs: students can
collapse a whole language's modules at once, and the summarizer no longer drags one section's
learning objectives into another section's exercise sessions (token savings).

- **Data model (fresh DB, schema.sql edited directly — no migration).** New `course_sections`
  table (`course_run_id`, slug, title, position). `course_modules.section_id` is now
  `NOT NULL`; `course_objectives.module_id` is now `NOT NULL` too — the chain
  objective → module → section is total (no orphan modules/objectives; a section must exist
  before its first module). `delete_run` cascades sections; `delete_section` hard-cascades its
  member modules (mirroring `delete_module`).
- **Secondary-objective rule rewritten** (`summarizer._tiered_objectives_for_exercise`):
  secondary = LOs whose module is (a) in a **section containing ≥1 of the exercise's selected
  primary LOs**, and (b) already **started** (`_module_started`). Derived from the primary
  selection (not the exercise's module), so an exercise may span sections while a clean
  single-language exercise never pulls the other language's LOs. Replaces the old
  "all earlier modules by position" rule.
- **Manager UI** (`CourseConfigView`): a Sections panel (create / rename / delete-with-cascade
  / reorder) and a required Section selector on the Add Module modal. Backend section CRUD +
  reorder + delete-impact routes; `GET /courses/{slug}` returns `sections`; `ModuleRequest`
  requires `section_id`; `ObjectiveRequest`/candidate-approval require a module.
- **Student views** group and collapse by section: exercise list (`groupExercisesBySection`,
  section→module→cards with a section-level collapse toggle) and My Skills (`objectives_view`
  now returns nested `sections`; `ObjectivesView` renders section→module with a section
  collapse; Expand/Collapse-all drives both levels).
- **Course package** export/import round-trips sections (module `section_slug`,
  objective `module_slug` both required and validated).
- **Tests.** New section rule cases in `test_tiered_evidence_scope` (single-section excludes
  other section, multi-section primary loads both, started-gate excludes future module);
  section repo/route/package tests; frontend `groupExercisesBySection`, ObjectivesView, and a
  CourseConfig section-create test. A conftest autouse fixture auto-provides a default
  section/module when a repo-level test omits the parent (production always supplies it).
  Frontend **1104 passed**; backend suite green.

## ✅ Gate learning-evidence extraction + stop sweep churn (2026-07-06)

Two summarization-pipeline fixes.

- **Manager-owned sessions never write student evidence.** `maybe_run_pipeline` already
  skipped manager "test exercise" runs via `is_test_run`, but that flag isn't carried by a
  mentor popup opened *inside* a test run (a manager-owned child mentor session) nor by a
  manager "view as user" impersonation session (an ordinary student-kind session owned by the
  manager's own account — impersonation is a frontend-only sessionStorage flag, so the manager
  keeps their own token). Both were producing learning evidence attributed to the manager.
  Added a single owner-role gate at the `maybe_run_pipeline` chokepoint (`_owner_is_manager`
  via `user_repo.get_by_id`): manager owner → skip. Returns False (no suppression) when the
  role can't be determined, leaving the other gates in charge. Covers all trigger paths (WS
  end/archive/clear, sweep, parent→child popup).
- **Backstop sweep no longer recirculates abandoned sub-threshold sessions.** A session with
  too few new turns to summarize never advanced any watermark, so it stayed a permanent sweep
  candidate — re-dispatched every interval (cheap no-op, but churn + unbounded candidate-set
  growth). The summary watermark can't be reused to suppress it (`last_summarized_message_id
  > 0` is read elsewhere as "actually summarized" — exercise history, analytics). Added a
  distinct `sweep_settled_message_id` high-water mark (schema.sql, `set_sweep_settled_message_id`);
  the below-threshold branch records `max(message id)` there and the sweep query excludes
  sessions whose newest message doesn't exceed it. Self-healing: a returning student's new
  messages push `max_id` past the mark; the untouched summary watermark keeps the turn count
  cumulative.
- **Sweep ordering/comment corrected.** Message ids are a global autoincrement, so an
  un-summarized session's "backlog" (`max_id - watermark`, watermark 0) is really its absolute
  id = recency, not staleness (the old docstring claimed "most stale first" — inverted). Now
  `ORDER BY max_id DESC`, documented, with the starvation trade-off noted (acceptable — real
  sessions summarize synchronously; the sweep only backstops recent misses).
- **Tests.** `test_maybe_run_pipeline` (manager impersonation + popup skip, student-owned
  regression guard), `test_backstop_sweep` (settle excludes-until-new-messages, monotonic
  setter, end-to-end no-redispatch-then-resummarise), `FakeRepo` updated in
  `test_pipeline_trigger`. Full backend suite → **1801 passed**. Commits: `e93cb26` (manager
  gate), `0e9e4fb` (sweep settle).

## ✅ Resizable modals + backdrop-close guard (2026-07-06)

Fixed the Evidence modal closing when you drag its corner resize grip, then extended
resizability to the other content-bearing modals with the same behavior.

- **Root cause:** the overlay closed on any `onClick`. Dragging the native `resize: both`
  grip to shrink the modal releases the mouse over the backdrop; the browser fires a
  `click` on the overlay (common ancestor of press/release), dismissing the modal.
- **Fix:** new `useBackdropClose(onClose)` hook returns `{onMouseDown, onClick}` that closes
  only when press *and* release both land on the overlay itself (`target === currentTarget`).
  Ignores stray resize clicks; also makes inner `stopPropagation` unnecessary.
- **Applied to:** EvidenceModal (refactored onto the hook), PopupTranscriptModal, MentorModal,
  ReviewQueueModal, DebriefModal, HelpModal, DraftExerciseModal (dismiss disabled while
  drafting), and the four exercise description modals (Office Hours, Pair Coding, Broken Code,
  Predict & Run). Small confirm/report dialogs intentionally left non-resizable.
- **CSS:** each variant gets self-contained resize rules (explicit default `width`/`height`,
  larger `max-*` for drag headroom, `min-*` floor, non-visible `overflow`). Mentor modal
  disables resize in its phone-fullscreen breakpoint.
- **Tests:** `useBackdropClose.test.ts` (5), EvidenceModal drag/backdrop cases, HelpModal
  drag/backdrop cases. Full frontend suite green (1099); tsc + eslint clean.

## ✅ Frontend lint cleanup — 61 issues → 0 (2026-07-06)

Cleared all 61 ESLint problems (`cd frontend && npm run lint`), mostly from the
`eslint-plugin-react-hooks@7` React Compiler rules. Lint, `tsc --noEmit`, and the full
frontend suite (1086 tests) all green.

- **Mechanical** (test files/lib): removed unused params/imports, `let`→`const`, typed
  `any[]` mock-call destructures as `[string, RequestInit]`, `as any`→`as ServerMessage`;
  justified `eslint-disable` for the ANSI `no-control-regex` and the `no-this-alias`
  singleton in `wsTestUtils.ts`.
- **react-hooks/refs** (ref writes/reads during render): moved `ref.current = …` sync
  assignments into effects (`useWebSocket`, `useLeaveOnBack`, `OfficeHoursView`,
  `PairCodingView`, `AssessorView`, `BrokenCodeView`, `MentorStandaloneView`); read
  `routeState.mode` instead of a ref in render; replaced copy-ID timer refs in
  `ConversationSidebar`/`ExerciseHistoryView` with self-clearing effects.
- **react-hooks/set-state-in-effect**: prop-driven resets rewritten as "adjust state
  during render" with prev-key guards (`CodePanel`, `NavigatorCodePanel`, `EvidenceModal`,
  `CourseConfigView`, `ExerciseConfigView`); `ConnectionBanner` re-keyed on `isConnected`
  with grace reset in cleanup; `useIsPhone` → `useSyncExternalStore`; async loaders wrapped
  in inline IIFEs (`ExerciseDataFilesSection`, `UserManagementView`, `ObjectivesView`,
  `ExerciseListView`); `loading` states initialized to avoid sync resets.
- **Other compiler rules**: `DiffView` running line-number counter extracted to a pure
  helper (immutability); `useConvId` `useMemo([])`→lazy `useState` initializer
  (preserve-manual-memoization); `EMPTY_CODE_STATE`/`formatBytes` moved to `codeState.ts` /
  `exerciseDataFiles.ts` (react-refresh only-export-components); `EvidenceModal` `codeHistory`
  wrapped in `useMemo` (exhaustive-deps).

---

Older entries are in [PROGRESS_ARCHIVE.md](PROGRESS_ARCHIVE.md).
