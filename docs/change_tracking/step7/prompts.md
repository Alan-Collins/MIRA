# Step 7 — Implement the Summarization Pipeline

> This is step 7 of 7 in @docs/Roadmap.md. Steps 1–6 are already complete.

## Overall Task
Implement the learning profile summarization pipeline. Here, we are going to implement a part of that pipeline. We are building the "engine" that handles data storage and LLM-based merging.

## Goal
The supervisor can already chat with users, but it has no memory of past sessions — every conversation starts cold. This step implements the learning profile pipeline that makes the supervisor genuinely useful over time: each session is summarized after it ends, new summaries are merged into a growing per-persona profile and then into a unified cross-persona profile, and that unified profile is injected into the supervisor's context so it can tailor its guidance to each student's specific history.

### Background
The pipeline is described in full in `docs/plan.md` (see "Summaries of prior interactions"). The three prompt templates it uses are already drafted in `docs/prompts/summarize_session.md`, `docs/prompts/merge_persona.md`, and `docs/prompts/merge_unified.md`. The `PromptLoader` class in `backend/src/aibil/personas/prompt_loader.py` handles template loading and `{placeholder}` substitution. The summary markers (`[MASTERED]`, `[PARTIAL: ...]`, `[MISCONCEPTION: ...]`, `[INTRODUCED]`, `[REGRESSION]`, `[ANCHOR: ...]`, `[PERSONA_ERROR: ...]`, `[USER_ERROR: ...]`, `[CORRECTED_BY_USER]`, `[UNRESOLVED_ERROR]`) appear in all three templates — do not rename them.

The pipeline runs after each session: summarize transcript → merge into per-persona profile → merge all persona profiles into unified profile.

## Step 7a — Summarization Core & Storage


### Structuring your work
Before starting, create a file called TASKS.md. As you complete each task, 
check it off. Before stopping for any reason, update TASKS.md with your 
exact stopping point and what the very next step is.


## Task
1. **Database Update**: Add `learning_profiles` and `session_summaries` tables to `backend/src/aibil/storage/schema.sql` as defined in `docs/plan.md`.
2. **Repository**: Create `backend/src/aibil/storage/profile_repository.py` with `get_profile`, `upsert_profile`, and `save_session_summary`.
3. **Summarization Service**: Implement `backend/src/aibil/summarization/summarizer.py`.
    - Use `PromptLoader` to load templates from `docs/prompts/`.
    - Implement `summarize_session`, `merge_persona_profile`, and `merge_unified_profile`.
    - Implement `run_pipeline(conv_id, user_id, persona_name)` to orchestrate these steps.
    - **Note**: Ensure the LLM calls use `AnthropicClient`. Format transcripts as "Role: Content" strings.

## Testing
- Create `backend/tests/test_summarization.py`.
- Mock the `AnthropicClient` to return specific marker-heavy strings (e.g., containing `[MASTERED]` or `[PERSONA_ERROR: ...]`).
- Verify that the final `upsert_profile` contains the expected merged text.

## Step 7b — Pipeline Integration & Injection

### Context
The `Summarizer` and `ProfileRepository` (implemented in Step 7a) provide the core logic for tracking student progress. This step wires those tools into the live WebSocket lifecycle, ensuring that sessions are automatically summarized on completion and the **Supervisor AI** is seeded with the student's history on every new interaction.

---

### Wiring: New Dependencies in `server.py`

Before implementing the tasks below, update `backend/src/aibil/server.py`'s `lifespan()` function to create and expose two new objects on `app.state`:

1. **`ProfileRepository`**: Instantiate as `ProfileRepository(repo._conn)`. Store as `app.state.profile_repo`.
2. **`Summarizer`**: Instantiate as `Summarizer(llm=<the existing AnthropicClient>, profile_repo=<the ProfileRepository above>, prompts_dir=settings.prompts_dir)`. Store as `app.state.summarizer`.

Also pass `profile_repo` into the `ChatService` constructor (see Task 3 for why).

Relevant imports:
- `from .storage.profile_repository import ProfileRepository`
- `from .summarization.summarizer import Summarizer`

---

### Task 1: Protocol Update

Update the communication schema to allow the client to explicitly end a learning session.

- **Backend** (`backend/src/aibil/ws/protocol.py`): Add an `EndSession` Pydantic model and include it in the `ClientMessage` union.
- **Frontend** (`frontend/src/lib/protocol.ts`): Add `EndSession` to the `ClientMessage` discriminated union.
- **Schema**:
  ```json
  { "type": "end_session", "conv_id": "string" }
  ```

---

### Task 2: Background Summarization Trigger

Integrate the summarization pipeline into the WebSocket lifecycle on both explicit end-session and implicit disconnect.

#### Summarizer interface (class is `Summarizer`, not `SummarizationService`)

- **Module**: `backend/src/aibil/summarization/summarizer.py`
- **Class**: `Summarizer`
- **Method** (full signature):
  ```python
  async def run_pipeline(
      self,
      conv_id: str,
      user_id: str,
      persona_name: str,
      messages: list[Message],
  ) -> None
  ```
  The caller is responsible for fetching `messages` from the repository and passing them in.

#### Eligibility check (apply before both triggers below)

Only fire the pipeline if **both** conditions are true:
1. The session kind (derived from `conv_id` via `kind_for_conv_id`) is `"student"` or `"pair_coder"`. Supervisor sessions are not summarized.
2. The conversation contains **at least 3 user messages** (i.e., `[m for m in messages if m.role == "user"]` has length ≥ 3).

If either condition fails, skip the pipeline silently.

#### Getting `persona_name`

Resolve it as `personas.resolve(conv_id).name`. For the current personas this yields `"student"` for main sessions and `"pair_coder"` for pair sessions.

#### Helper method on `ChatService`

To avoid duplicating eligibility logic, add the following method to `ChatService`:

```python
async def maybe_run_pipeline(
    self,
    conv_id: str,
    user_id: str,
    summarizer: "Summarizer",
) -> None:
```

This method should:
1. Check the session kind — skip if not `"student"` or `"pair_coder"`.
2. Fetch messages via `self._repo.list_messages(conv_id)`.
3. Count user messages — skip if fewer than 3.
4. Resolve `persona_name` via `self._personas.resolve(conv_id).name`.
5. Call `await summarizer.run_pipeline(conv_id, user_id, persona_name, messages)`.

Callers then wrap it with `asyncio.create_task(chat_service.maybe_run_pipeline(...))`.

#### Explicit trigger (`backend/src/aibil/ws/handler.py`)

When an `EndSession` message is dispatched:
1. Retrieve `ws.app.state.summarizer` (or inject `Summarizer` into `WSHandler.__init__` — either is acceptable).
2. Call `asyncio.create_task(self._chat.maybe_run_pipeline(msg.conv_id, user_id, summarizer))`.
3. `user_id` is already passed into `dispatch()` as a parameter.

#### Implicit trigger (`backend/src/aibil/ws/routes.py`)

In the `finally` block of `websocket_endpoint`, after unregistering connections, add:

```python
summarizer = ws.app.state.summarizer
for conv_id in joined:
    asyncio.create_task(
        handler._chat.maybe_run_pipeline(conv_id, user.username, summarizer)
    )
```

`joined` is already the set of `conv_id`s the socket successfully joined, so a non-empty `joined` is the definition of "a session was active." No additional active-session check is needed beyond what `maybe_run_pipeline` already guards internally.

---

### Task 3: Supervisor Profile Injection

Seed the Supervisor AI with the student's unified learning profile at session start.

#### Update `ChatService.__init__`

Add an optional parameter:
```python
profile_repo: ProfileRepository | None = None,
```
Store it as `self._profile_repo = profile_repo`.

#### Update `on_join()`

In `backend/src/aibil/orchestration/chat_service.py`, inside `on_join()`, add a new branch for supervisor kinds **after** `ensure_session` is called and the history snapshot is sent. Apply this to both `"supervisor"` and `"supervisor_standalone"` kinds:

```python
if kind in ("supervisor", "supervisor_standalone") and self._profile_repo and user_id:
    profile = await self._profile_repo.get_profile(user_id, "unified")
    if profile:
        # inject into the system prompt at call time (see on_chat_message)
        self._unified_profiles[conv_id] = profile
```

Store the fetched profile in a new dict `self._unified_profiles: dict[str, str]` (initialize in `__init__` alongside `_code_state`).

Then in `on_chat_message()`, for both `"supervisor"` and `"supervisor_standalone"` kinds, prepend the profile to the system prompt if present:

```python
profile = self._unified_profiles.get(conv_id)
if profile:
    system = f"[CONVERSATION MEMORY]\n<summary>\n{profile}\n</summary>\n[END CONVERSATION MEMORY]\n\n" + system
```

Note: `on_chat_message` is where the system prompt is actually assembled, so that is the correct injection point — not `on_join`.

---

### Testing Requirements

#### File: `backend/tests/test_pipeline_trigger.py`

**Test 1 — `asyncio.create_task` is used (non-blocking)**
Assert that when an `end_session` message is dispatched, `asyncio.create_task` is called rather than `await`-ing the pipeline directly, so the handler returns immediately. Use `unittest.mock.patch` on `asyncio.create_task` to assert it was called once with the coroutine.

**Test 2 — Pipeline not triggered for short sessions**
Assert that `Summarizer.run_pipeline` is never called when the conversation has fewer than 3 user messages.

**Test 3 — Pipeline not triggered on disconnect before joining**
Assert that if `joined` is empty (the socket disconnected before sending any `join` message), `maybe_run_pipeline` is never called.

#### File: `backend/tests/test_chat_service_supervisor.py`

**Test 4 — Supervisor `on_join` injects unified profile into subsequent chat**
Seed the DB with a `"unified"` profile for the test user. Call `on_join()` for a `supervisor`-kind `conv_id`, then call `on_chat_message()`. Assert that the system prompt passed to the LLM contains the `[CONVERSATION MEMORY]` block with the profile text.

**Test 5 — Supervisor `on_join` does not inject when no profile exists**
Call `on_join()` for a supervisor session with no profile in the DB. Assert that the system prompt passed to the LLM does **not** contain `[CONVERSATION MEMORY]`.

---

### Files to Reference During Implementation

- `backend/src/aibil/summarization/summarizer.py` — `Summarizer` class and `run_pipeline` signature
- `backend/src/aibil/storage/profile_repository.py` — `ProfileRepository.get_profile(user_id, persona_name)`: pass `"unified"` for the cross-persona profile
- `backend/src/aibil/ws/handler.py` — existing message dispatch pattern
- `backend/src/aibil/ws/routes.py` — existing `joined` set and `finally` block
- `backend/src/aibil/orchestration/chat_service.py` — `on_join` and `on_chat_message` structure
- `backend/src/aibil/server.py` — lifespan wiring for new `app.state` entries
- `backend/src/aibil/personas/registry.py` — `kind_for_conv_id` and `PersonaRegistry.resolve`
- `backend/tests/test_summarization.py` — fixture and mock patterns to follow


## Step 7c — Frontend Controls & Manager Visibility

### Context

Steps 7a and 7b are complete. The summarization pipeline is fully wired:
- `EndSession` is already defined in `backend/src/aibil/ws/protocol.py` and `frontend/src/lib/protocol.ts`.
- The `EndSession` handler in `backend/src/aibil/ws/handler.py` already triggers the pipeline.
- `ProfileRepository` is at `request.app.state.profile_repo`; the unified profile is stored with `persona_name = "unified"`.

This step adds the user-facing "End Session" button and the manager-facing profile viewer.

### Task

#### 1. End Session button — `MainView.tsx` and `PairCodingView.tsx`

Add an "End Session" button to both views. When clicked it should:
1. Send `{ type: 'end_session', conv_id: convId }` via the existing `send()` hook (same pattern as `archive_session` calls in both files).
2. Call `navigate('user-home')` (imported from `../lib/navigate`, already used in both files).

Use the `btn-danger` button style from `docs/style-guide.md`. Place the button in the `<TopBar>` children slot — both views already pass children to `<TopBar>` in their active-session render branch (see the existing `Start Again` / `Run` buttons for the pattern).

#### 2. Manager API route — add to `backend/src/aibil/manager/user_routes.py`

Add a new endpoint to the existing `user_routes.py` file (prefix `/manager/users`):

```
GET /manager/users/{user_id}/profile
```

- Protect with `Depends(require_role("manager"))` — identical to every other route in that file.
- Call `await request.app.state.profile_repo.get_profile(user_id, "unified")`.
- Always return HTTP 200 with body `{ "profile_text": <str> | null }`.

Response model:
```python
class ProfileResponse(BaseModel):
    profile_text: str | None
```

#### 3. Learning Profile tab — `frontend/src/views/ReportingView.tsx`

The user detail section is an inline expanded row rendered when `selectedUserId === row.user_id` (lines 142–171). Currently it shows only a session table. Add a tab strip that switches between a **"Sessions"** tab (existing session table, unchanged) and a **"Learning Profile"** tab.

The "Learning Profile" tab should:
- Fetch `GET /manager/users/{user_id}/profile` with `authHeaders()` when the tab is first selected (lazy — do not fetch on row expand).
- Display `profile_text` inside a `<pre className="profile-text">` block.
- Show a loading state while fetching and a `"No profile yet."` message when `profile_text` is `null`.

Add a CSS rule for `.profile-text` in the existing reporting stylesheet:
```css
.profile-text {
  white-space: pre-wrap;
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  background: var(--surface-2);
  padding: var(--space-3);
  border-radius: var(--radius-sm);
  margin: 0;
}
```
Use token names from `docs/style-guide.md` — adjust if the exact variable names differ from what is defined in `frontend/src/styles/tokens.css`.

### Testing

Follow the TDD workflow in `CLAUDE.md`: write tests first, confirm red, implement, confirm green, run full suite.

#### Frontend

Add to **`frontend/src/views/MainView.test.tsx`**:
- "End Session button sends `end_session` message" — assert `send` is called with `{ type: 'end_session', conv_id: <id> }`.
- "End Session button navigates to user-home" — assert `navigate` is called with `'user-home'`.

Add the same two tests to **`frontend/src/views/PairCodingView.test.tsx`** (or create it if it does not exist, following `MainView.test.tsx` conventions).

#### Backend

Add to **`backend/tests/test_manager_routes.py`** (create if it does not exist, following the aiosqlite + FastAPI `TestClient` pattern used in other route tests):
- `test_profile_returns_null_when_absent` — no profile row exists; endpoint returns `{ "profile_text": null }`.
- `test_profile_returns_text_when_present` — insert a `learning_profiles` row with `persona_name = "unified"`; endpoint returns the correct `profile_text`.
- `test_profile_requires_manager_role` — a user-role token receives 403.

#### Run full suites after green
```bash
cd backend && uv run pytest
cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test
```
