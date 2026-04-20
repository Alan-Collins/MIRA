# Step 4 — Pair Coding Scenario: Summary of Changes

## Overview

Step 4 adds the Pair Coding learning scenario to AIBiL Learn. Where the TA Office Hours scenario is read-only (the student explains concepts in text), Pair Coding introduces shared code ownership: the AI can either **drive** (write code while the human directs) or **navigate** (guide with text while the human writes code). The step adds an editable code panel, a new AI persona, supporting protocol messages, exercise configuration, and full routing.

---

## Backend Changes

### Database migration — `backend/src/aibil/storage/sqlite.py`

Three new nullable columns are added to the `exercises` table via `_apply_migrations()`, matching the existing pattern for the `user_id` migration:

| Column | Type | Purpose |
|---|---|---|
| `mode` | TEXT | `"driver"` or `"navigator"` |
| `competence` | TEXT | `"low"`, `"medium"`, or `"high"` |
| `starter_code` | TEXT | Initial code shown to students at session start |

These columns are only semantically meaningful when `kind = "pair_coding"`.

### Exercise data layer — `backend/src/aibil/storage/exercise_repository.py`

- `Exercise` dataclass gains three optional fields: `mode`, `competence`, `starter_code` (all default to `None`).
- `_row_to_exercise()` reads the new columns from positional row indices 9–11.
- All SQL SELECT statements extended to include the three new columns.
- `create()` and `update()` accept and persist the new fields; `update()` adds all three to its `allowed` set.

### Exercise HTTP routes — `backend/src/aibil/exercise/routes.py`

- `ExerciseResponse` now includes `mode`, `competence`, `starter_code` in its response payload and `from_exercise()` mapper.
- `CreateExerciseRequest` and `UpdateExerciseRequest` both accept the three new optional fields.
- The `POST /exercises` handler passes the new fields through to `repo.create()`.

### Pair coder persona — `backend/src/aibil/personas/pair_coder.py` *(new file)*

- `build_pair_coder_persona(exercise, mode, competence) -> Persona` returns a `Persona` whose `prefill` is `"{"` in driver mode (forcing JSON output) and `None` in navigator mode (plain text).
- `RESPONSE_SCHEMA_HINT` is the same JSON schema string used for student personas; it is appended to the system prompt in driver mode only.

### Prompt template — `docs/prompts/pair_coder_persona.md` *(new file)*

Accepts five placeholders: `{mode}`, `{competence}`, `{exercise_description}`, `{manager_prompt}`, `{starter_code}`. Instructs the AI on:

- **Driver mode**: always produce code; never ask the human to write it.
- **Navigator mode**: produce text only; always set `code` to `null`.
- **Competence levels**: low makes deliberate mistakes and asks for help; medium is correct but misses optimisations; high is proficient but defers to the human.

### Persona registry — `backend/src/aibil/personas/registry.py`

`kind_for_conv_id()` gains a `"pair"` prefix branch that returns `"pair_coder"`. Sessions with conv_ids starting with `"pair-"` are therefore stored with `kind = "pair_coder"` in the `sessions` table.

### WebSocket protocol — `backend/src/aibil/ws/protocol.py`

Two new Pydantic models are added to the **client → server** direction:

```
CodePayload  { language, content, args }
RunCodeRequest  { type: "run_code", conv_id, code: CodePayload }
```

`RunCodeRequest` is added to the `ClientMessage` discriminated union.

### WS handler — `backend/src/aibil/ws/handler.py`

`dispatch()` gains an `isinstance(msg, RunCodeRequest)` branch that calls `chat_service.on_run_code()`.

### Chat service — `backend/src/aibil/orchestration/chat_service.py`

Four substantive changes:

1. **`on_join`**: when `kind == "pair_coder"`, loads the active `pair_coding` exercise from `ExerciseRepository` and stores it in `_session_exercise`. After emitting the `HistorySnapshot`, if the exercise has `starter_code`, emits a `CodeUpdate` containing it. This seeds the editable panel when the student first connects (or reconnects).

2. **`on_chat_message`**: adds an `elif kind == "pair_coder"` branch. It builds the system prompt by rendering `pair_coder_persona.md` with the exercise's `mode`, `competence`, `description`, `manager_prompt`, and `starter_code`. In driver mode `RESPONSE_SCHEMA_HINT` is appended and `prefill = "{"` is used. The raw LLM reply is passed to `_handle_pair_reply()`.

3. **`_handle_pair_reply(conv_id, mode, raw)`** *(new)*: in navigator mode, emits the raw text as a `ServerChatMessage` with `sender="Pair Coder"`. In driver mode, parses the JSON reply, emits a `ServerChatMessage` for the `response_message` field, and (if `language` is `"python"` or `"bash"`) calls `_handle_code_emission()` to emit a `CodeUpdate` and run the code. A `null` or `language: "none"` code field is handled gracefully by skipping the code path.

4. **`on_run_code(conv_id, language, content, args)`** *(new)*: delegates directly to `_handle_code_emission()`, allowing the frontend "Run" button to trigger code execution without a chat message.

5. **`_display_content()`**: extended to handle `"pair_coder"` kind the same way as `"student"` — tries to extract `response_message` from JSON for driver-mode history display; falls back to raw content for navigator-mode.

---

## Frontend Changes

### Protocol types — `frontend/src/lib/protocol.ts`

`CodePayload` and `RunCodeRequest` interfaces added; `RunCodeRequest` added to the `ClientMessage` union, mirroring the backend.

### Conv ID — `frontend/src/lib/convId.ts`

`getPairConvId()` added, using localStorage key `"aibil:pair:conv_id"` and prefix `"pair"`.

### Navigation — `frontend/src/lib/navigate.ts` and `frontend/src/App.tsx`

`'pair-coding'` added to the `AppRoute` type. `App.tsx` routes the `'pair-coding'` case to `<PairCodingView />`.

### EditableCodePanel — `frontend/src/components/code/EditableCodePanel.tsx` *(new file)*

A `<textarea>`-based code panel with the same visual shell (`.code-panel`, `.panel-header`, `.filename-badge`) as `CodePanel`. Props: `language`, `value: string`, `onChange: (newCode: string) => void`. The textarea carries `aria-label="code editor"` for accessible test queries and `spellCheck={false}`. The filename badge derives from language: `solution.py` / `solution.sh` / `solution.txt`.

### PairCodingView — `frontend/src/views/PairCodingView.tsx` *(new file)*

Top-level view for pair coding sessions. Key design choices:

- Uses `getPairConvId()` directly (not `useConvId()`) to get a stable `"pair-"` prefixed conversation ID.
- Tracks two pieces of code state: `codeValue: string` (the textarea content) and `codeLanguage: Language`.
- `code_update` server messages update both `codeValue` and `codeLanguage`, seeding the panel with starter code on join and AI-written code in driver mode.
- **Combined send**: `handleSend(text)` checks whether `codeValue` is non-empty. If it is, the `chat_message` content is formatted as:
  ```
  [CODE CHANGE]
  {user message}

  ```{language}
  {code}
  ```
  ```
  This means the AI always sees both the human's commentary and the current code state in a single message.
- **Run button**: sends a `RunCodeRequest` with the current `codeValue` and `codeLanguage`. Code execution proceeds via `SubprocessRunner` on the backend and results appear in `TerminalPanel`.
- Layout mirrors `MainView`: TopBar (with Run button), left column (EditableCodePanel + TerminalPanel), right column (ChatPanel).

### UserHomeView — `frontend/src/views/UserHomeView.tsx`

A second `fetch` call added to `useEffect`, retrieving `/exercises/active?kind=pair_coding`. The Pair Coding card now uses the same active/inactive/loading pattern as the TA Office Hours card: enabled and navigable when an exercise is active, shows the exercise title, shows a "Not currently active." badge otherwise.

### ExerciseConfigView — `frontend/src/views/ExerciseConfigView.tsx`

- A **tab bar** (TA Office Hours / Pair Coding) added above the toolbar. Switching tabs reloads the exercise list for that kind and resets the form state.
- The form is conditionally rendered based on `activeTab`. The TA form is unchanged. The **Pair Coding form** adds three new fields:
  - **Mode** — `<select>`: Driver (AI writes code) or Navigator (AI guides)
  - **AI competence** — `<select>`: Low / Medium / High
  - **Starter code** — `<textarea>`: initial code shown to students

### CSS

**`frontend/src/styles/code.css`** — `.editable-code` styles the `<textarea>`: full width/height, code font, dark background matching the panel, no border, no resize handle, focus changes background to `--surface2`.

**`frontend/src/styles/exercise-config.css`** — adds:
- `.tab-bar` / `.tab-btn` / `.tab-btn--active` — horizontal tab navigation following the design system tokens
- `.exercise-card__meta` — small monospace line showing mode/competence on Pair Coding exercise cards
- `.run-code-btn` — compact sizing for the Run button in the TopBar
- `select` added to `.exercise-form input, textarea, select` styling rules

---

## Tests Added

### Backend

| File | Tests | What is covered |
|---|---|---|
| `backend/tests/test_pair_coder_persona.py` | 11 | `build_pair_coder_persona()` for all mode/competence combinations; `RESPONSE_SCHEMA_HINT` contents; prompt template exists with correct placeholders |
| `backend/tests/test_chat_service_pair.py` | 13 | `on_join` emits/skips starter code; `on_chat_message` driver path emits `CodeUpdate` and `ServerChatMessage`; `null`/`"none"` code fields skipped; navigator path emits plain text and no `CodeUpdate`; `on_run_code` calls runner and emits `TerminalOutput` + `CodeUpdate` |

### Frontend

| File | Tests | What is covered |
|---|---|---|
| `frontend/src/components/code/EditableCodePanel.test.tsx` | 6 | Renders value; `onChange` fires on edit; title label; language-specific filename badge; spellCheck disabled |
| `frontend/src/views/PairCodingView.test.tsx` | 6 | Join sends `pair-` conv_id; `code_update` seeds textarea; combined send bundles `[CODE CHANGE]` format; plain send when no code; Run button fires `RunCodeRequest`; `terminal_output` displayed |

**Total: 120 backend tests, 199 frontend tests — all passing.**

---

## Files Changed or Created

```
docs/prompts/pair_coder_persona.md                   (new)
docs/change_tracking/step4/summary.md                (new)
docs/change_tracking/step4/uat_script.md             (new)

backend/src/aibil/storage/sqlite.py                  (migration)
backend/src/aibil/storage/exercise_repository.py     (new columns)
backend/src/aibil/exercise/routes.py                 (new fields)
backend/src/aibil/personas/pair_coder.py             (new)
backend/src/aibil/personas/registry.py               (pair-* prefix)
backend/src/aibil/ws/protocol.py                     (RunCodeRequest)
backend/src/aibil/ws/handler.py                      (dispatch)
backend/src/aibil/orchestration/chat_service.py      (pair_coder support)

backend/tests/test_pair_coder_persona.py             (new)
backend/tests/test_chat_service_pair.py              (new)

frontend/src/lib/protocol.ts                         (RunCodeRequest)
frontend/src/lib/convId.ts                           (getPairConvId)
frontend/src/lib/navigate.ts                         (pair-coding route)
frontend/src/App.tsx                                 (PairCodingView case)
frontend/src/components/code/EditableCodePanel.tsx   (new)
frontend/src/views/PairCodingView.tsx                (new)
frontend/src/views/UserHomeView.tsx                  (pair card)
frontend/src/views/ExerciseConfigView.tsx            (Pair Coding tab)
frontend/src/styles/code.css                         (.editable-code)
frontend/src/styles/exercise-config.css              (tabs, meta, run btn)

frontend/src/components/code/EditableCodePanel.test.tsx  (new)
frontend/src/views/PairCodingView.test.tsx               (new)
frontend/src/views/UserHomeView.test.tsx                  (updated)
```
