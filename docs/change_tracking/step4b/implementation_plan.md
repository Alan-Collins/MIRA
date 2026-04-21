# Step 4b Implementation Plan

## Overview

This plan covers 10 features grouped into 9 implementation steps. The features span session lifecycle management, UX improvements, user account management, and exercise control. The implementation order differs from the original feature numbering to respect dependencies and group related work.

---

## Original Feature Mapping

| Feature | Original # | Step |
|---------|-----------|------|
| Deactivate exercise button | 1 | Step 1 |
| Leave exercise button | 2 | Step 2 |
| CODE CHANGE message filtering | 9 | Step 3 |
| Session archiving infrastructure | — | Step 4 |
| Exercise-session lifecycle + edit warning/reset | 3 + 10 | Step 5 |
| "Start again" for pair coding | 4 | Step 6 |
| Manager control of student reset | 5 | Step 7 |
| User management (create/list/delete) | 6 | Step 8 |
| Settings page + change password | 7 + 8 | Step 9 |

---

## Dependency Graph

```
Step 1 (deactivate)       — independent
Step 2 (leave button)     — independent
Step 3 (code change filter) — independent
Step 4 (archive infra)    — independent; required by Steps 5, 6, 7
Step 5 (session lifecycle) — requires Step 4
Step 6 (start again)      — requires Step 4
Step 7 (reset control)    — requires Step 6 (button must exist first)
Step 8 (user management)  — independent
Step 9 (settings + password) — independent
```

---

## Step 1 — Deactivate Exercise Button

**Features covered:** Original #1

**What:** Add a "Deactivate" button in the exercise configuration panel for exercises that are currently active. This is distinct from Delete — it keeps the exercise in the database but sets `is_active = false`.

**Backend changes:**
- Add `POST /exercises/{id}/deactivate` endpoint following the pattern of the existing `/activate` endpoint (in `backend/src/aibil/exercise/routes.py`)
- The endpoint calls `exercise_repo.update(id, is_active=False)` — the existing `update()` method supports this

**Frontend changes:**
- In `ExerciseConfigView.tsx`: show a "Deactivate" button for exercises where `is_active === true`
- The Deactivate button is **in addition to** the existing "Activate" button logic (currently only inactive exercises show Activate)
- On click: confirmation dialog → call new endpoint → refresh exercise list

**Database changes:** None — `is_active` column already exists.

**Testing:** Backend endpoint test; frontend test verifying button visibility and confirmation flow.

---

## Step 2 — Leave Exercise Button

**Features covered:** Original #2

**What:** A "Leave" button visible in all exercise views (TA Office Hours = `MainView`, Pair Coding = `PairCodingView`) that navigates the user back to the user home page (`user-home`).

**Design note (from user):** The button always navigates to `user-home`, even when a manager is impersonating a student. Return to manager home is only available via the existing "stop impersonating" flow.

**Frontend changes only:**
- Add a "Leave Exercise" button to the `TopBar` component (already used in both views) or as a standalone button near the top of each view
- On click: dispatch `aibil:navigate` custom event with `'user-home'`
- No confirmation needed — the student can return to the exercise

**Testing:** Frontend test verifying navigation event is fired.

---

## Step 3 — CODE CHANGE Message Filtering

**Features covered:** Original #9

**What:** In `PairCodingView`, messages with content starting with `[CODE CHANGE]` are currently both sent to the AI and appended to the chat history display. They should continue to be sent to the AI (so the AI has code context), but should NOT appear in the chat panel shown to the user.

**Frontend changes only:**
- In `PairCodingView.tsx`, the `handleMessage` callback (or wherever incoming WS messages are processed) currently appends all `chat_message` messages to the chat history.
- Add a filter: skip appending to chat display if `message.content.startsWith('[CODE CHANGE]')` (or equivalent pattern that matches how the client sends these messages)
- The message IS still sent to the server — only display is suppressed

**Testing:** Frontend test verifying CODE CHANGE messages are filtered from display but send logic is unaffected.

---

## Step 4 — Session Archiving Infrastructure

**Features covered:** Foundation for Steps 5, 6, 7

**What:** Currently "Clear chat" permanently deletes messages from the database. Per design, clearing should instead *archive* the session (preserve messages in DB, create a new conversation). This step lays the data model and protocol foundations.

**Database schema changes (soft migrations in `sqlite.py._apply_migrations`):**
```sql
ALTER TABLE sessions ADD COLUMN exercise_id INTEGER   -- links session to exercise; no FK enforced
ALTER TABLE sessions ADD COLUMN archived INTEGER DEFAULT 0  -- 0=active, 1=archived
ALTER TABLE sessions ADD COLUMN archive_reason TEXT   -- 'student_reset', 'exercise_reset', etc.
```

**Backend changes:**
- `SqliteRepository` (`storage/sqlite.py`):
  - Add `archive_session(conv_id: str, reason: str) -> None` method: sets `archived=1, archive_reason=reason`
  - Add `set_session_exercise(conv_id: str, exercise_id: int) -> None` method
  - Add `get_active_sessions_for_exercise(exercise_id: int) -> list[Session]` method: returns sessions where `exercise_id=? AND archived=0`
  - Keep `clear_messages()` intact (still used internally / for tests), but stop calling it from `on_chat_cleared`
- `ChatService.on_chat_cleared()` (`orchestration/chat_service.py`):
  - Change: instead of calling `clear_messages()`, call `archive_session(conv_id, 'student_reset')`
  - Still emit `TerminalClear` and `CodeClear` to the client
  - **Do not** delete the conv_id from `_session_exercise` or `_code_state` — the client will join with a new conv_id immediately after
- `on_join()`: After `ensure_session`, call `set_session_exercise(conv_id, exercise.id)` if an active exercise is found
- `ws/protocol.py`: Add new client → server message:
  ```python
  class ArchiveSession(BaseModel):
      type: Literal["archive_session"] = "archive_session"
      conv_id: str
      reason: str = "student_reset"
  ```
  Add to `ClientMessage` union. (This is used by the frontend before generating a new conv_id.)
- `ws/handler.py`: Handle `ArchiveSession` messages → call `chat_service.on_archive_session(conv_id, reason)`
- `ChatService`: Add `on_archive_session(conv_id, reason)` — calls `archive_session()`, clears in-memory state for that conv_id

**Frontend changes:**
- `frontend/src/lib/protocol.ts`: Add `ArchiveSession` client message type
- The actual "Clear chat" flow change (sending `archive_session` and generating a new conv_id) is deferred to **Step 6** for pair coding and **Step 5** for TA office hours, since both depend on the localStorage restructure from Step 5.
- For now: `on_chat_cleared` behavior in `ChatService` changes from delete-to-archive on the backend. The frontend behavior is unchanged until Steps 5/6.

**TODO comment:** Add a comment in `on_archive_session` and `on_chat_cleared`:
```python
# TODO(step7-roadmap): When session summarization is implemented, trigger a
# summary job here before archiving. See docs/prompts/summarize_session.md.
```

**Testing:**
- Backend: test `archive_session()`, `get_active_sessions_for_exercise()`, `set_session_exercise()`
- Backend: test `on_chat_cleared` no longer deletes messages (messages still present after clear)
- Backend: test `on_join` sets exercise_id on new sessions

---

## Step 5 — Exercise-Session Lifecycle + Edit Warning/Reset

**Features covered:** Original #3 and #10

**What:** Two tightly coupled features:
1. Students get the correct conversation (fresh or resumed) based on the currently active exercise and its version
2. Managers are warned when editing an exercise has active sessions, and if they confirm, all active sessions for that exercise are archived and connected students are notified live

### Sub-feature 5a: Frontend localStorage restructure

**Current:** One conv_id per exercise kind (`aibil:main:conv_id`, `aibil:pair:conv_id`)

**New:** A keyed map per exercise kind in `frontend/src/lib/convId.ts`:
```
localStorage["aibil:sessions:ta_office_hours"] = JSON { exerciseKey → convId }
localStorage["aibil:sessions:pair_coding"]      = JSON { exerciseKey → convId }
```
Where `exerciseKey = "${exercise.id}_${exercise.updated_at}"`.

**Logic on exercise view load:**
1. Fetch active exercise (`/exercises/active?kind=...`)
2. If no active exercise → show "No active exercise" message, do not connect WS
3. Form exerciseKey from `exercise.id` + `exercise.updated_at`
4. Look up exerciseKey in sessions map:
   - Found → use stored conv_id (returning to same exercise state)
   - Not found → generate new conv_id, store in map
5. If NOT found AND the map contains any key with the same `exercise.id` prefix → show a notification banner: "This exercise has been updated since your last session. A new session has been started."
6. Join WS with the resolved conv_id

**API change:** The `ExerciseResponse` in `routes.py` already returns `updated_at`. No backend change needed for this sub-feature.

**Files changed:**
- `frontend/src/lib/convId.ts`: Complete redesign with new exported functions `getOrCreateConvId(kind, exercise)` and `freshConvId(kind, exercise)` (for "start again" / reset flows)
- `frontend/src/views/MainView.tsx`: Use new `getOrCreateConvId` after fetching active exercise
- `frontend/src/views/PairCodingView.tsx`: Same
- `frontend/src/hooks/useConvId.ts` or equivalent: May need updating depending on how conv_id is currently initialized

### Sub-feature 5b: Active session count endpoint

**Backend changes:**
- Add `GET /exercises/{id}/session-count` endpoint (manager only) returning `{ active_count: int }`
- Uses `get_active_sessions_for_exercise(exercise_id)` from Step 4

### Sub-feature 5c: Exercise edit warning in frontend

**Frontend changes (`ExerciseConfigView.tsx`):**
- Before showing the save-confirmation on exercise edit, call `GET /exercises/{id}/session-count`
- If `active_count > 0`: show confirmation modal:
  > "X student(s) have active sessions for this exercise. Saving changes will archive their current sessions and they will start fresh. Continue?"
- If confirmed → submit edit as normal
- If cancelled → stay in edit form without saving

### Sub-feature 5d: Backend session archiving on exercise edit

**Backend changes (`exercise/routes.py`, `PUT /exercises/{id}`):**
- After saving the exercise, call `get_active_sessions_for_exercise(exercise_id)` and archive all returned sessions with `reason='exercise_reset'`
- Then push `ExerciseReset` WS message to any currently connected sessions

**New server → client WS message:**
```python
class ExerciseReset(BaseModel):
    type: Literal["exercise_reset"] = "exercise_reset"
    message: str = "This exercise has been updated by your manager. Your session has been archived."
```
Add to `ServerMessage` union in `protocol.py`. Mirror in `protocol.ts`.

**`ChatService`**: Add `notify_exercise_reset(exercise_id: int)` — iterates `_session_exercise`, finds conv_ids for the exercise, sends `ExerciseReset` via connection manager.

The exercise route needs access to the `ChatService`. Access it via `request.app.state.chat_service` (add it to server.py app state).

**Frontend changes:**
- Handle `exercise_reset` WS message in both `MainView.tsx` and `PairCodingView.tsx`
- On receipt: show modal/banner → call `freshConvId(kind, updatedExercise)` to get new conv_id → re-join WS with new conv_id → clear local chat/code state

**Testing:**
- Backend: test session archiving on exercise PUT
- Backend: test `notify_exercise_reset` calls WS correctly
- Frontend: test localStorage key logic (correct conv_id for same/updated/new exercise)
- Frontend: test edit warning modal appears when session-count > 0

---

## Step 6 — "Start Again" for Pair Coding

**Features covered:** Original #4

**What:** A "Start Again" button in `PairCodingView` that archives the current session and begins a completely fresh conversation (new conv_id, blank code, blank chat, no history sent to AI).

**The mechanism:** 
1. User clicks "Start Again" → confirmation dialog
2. Frontend sends `archive_session` WS message with `reason='student_reset'`
3. Frontend calls `freshConvId('pair_coding', currentExercise)` — this generates a new conv_id and updates the sessions map (keyed by exercise)
4. Frontend clears local chat/code/terminal state
5. Frontend sends `join` with new conv_id
6. New session is created on backend; starter code is re-sent if applicable

**This also applies to "Clear Chat" in TA Office Hours (`MainView.tsx`):**
- The existing "Clear Chat" button in MainView should be changed to use the same archive + new-conv-id flow
- Old behavior (delete messages) is replaced by archive + fresh session

**Frontend changes:**
- `PairCodingView.tsx`: Add "Start Again" button, implement archive+fresh flow
- `MainView.tsx`: Update "Clear Chat" to archive+fresh flow (was previously `ChatCleared` WS message)

**Note:** The `ChatCleared` WS message and `on_chat_cleared` backend handler can be kept for now (supervisor still uses clear chat, and tests may reference it). Only the student-facing clear is changed to archive.

**TODO comment in both view files:**
```typescript
// TODO(step7-roadmap): When session summarization is implemented, the archive
// step should also trigger an async summary job. See docs/prompts/summarize_session.md.
```

**Testing:** Frontend test verifying archive flow, new conv_id generation, and UI reset.

---

## Step 7 — Manager Control of Student Reset

**Features covered:** Original #5

**What:** A per-exercise setting `allow_student_reset` (boolean, default `true`). When set to `false` by the manager, the "Clear Chat" button (TA office hours) and "Start Again" button (pair coding) are visually disabled with tooltip text: *"This option has been turned off for this exercise by the exercise manager."*

**Database changes:**
```sql
ALTER TABLE sessions  -- no change needed
ALTER TABLE exercises ADD COLUMN allow_student_reset INTEGER DEFAULT 1
```

**Backend changes:**
- `exercise_repository.py`: Add `allow_student_reset: bool` to `Exercise` dataclass
- `exercise/routes.py`:
  - Add `allow_student_reset: bool = True` to `CreateExerciseRequest`, `UpdateExerciseRequest`, `ExerciseResponse`
  - `from_exercise()` maps the new field

**Frontend changes:**
- `ExerciseConfigView.tsx`: Add "Allow students to reset their session" checkbox to both TA and Pair Coding exercise create/edit forms
- `MainView.tsx`: Fetch active exercise (already done). If `activeExercise.allow_student_reset === false`:
  - Render "Clear Chat" button as `disabled`
  - Add `title` attribute: "This option has been turned off for this exercise by the exercise manager."
- `PairCodingView.tsx`: Same for "Start Again" button

**Testing:**
- Backend: test `allow_student_reset` field in create/update/get
- Frontend: test button disabled state and tooltip text

---

## Step 8 — User Management

**Features covered:** Original #6

**What:** Managers can create new student accounts, list all student accounts, and delete student accounts. Passwords are never returned to the frontend.

**Backend changes (`auth/` module):**
- New `UserResponse` Pydantic model: `{ username: str, role: str, created_at: str }` — no password field
- New `CreateUserRequest`: `{ username: str, password: str, role: str = "user" }`
- Add endpoints to `auth/routes.py` (manager-only):
  - `POST /users` — create user; hash password; return `UserResponse`
  - `GET /users` — list all users; return `list[UserResponse]`
  - `DELETE /users/{username}` — delete user; 404 if not found; prevent deleting self
- `SqliteRepository` (or `UserRepository`): Add `list_users()`, `delete_user(username)` methods to the DB layer
- Validation: username min 3 chars, password min 8 chars; return 409 if username already taken

**Frontend changes:**
- `ManagerHomeView.tsx`: Replace "System Configuration (coming soon)" placeholder with a functional "User Management" section containing a link/button to a user management panel
- New component or sub-view `UserManagementPanel` (can be inline in manager home or a separate route): 
  - Table of existing users: columns = username, role, created_at, and a "Delete" button
  - Confirmation dialog before delete
  - "Create User" form: username + password fields + submit
  - Success/error feedback

**Testing:**
- Backend: test create, list, delete endpoints; test duplicate username returns 409; test manager cannot delete themselves
- Frontend: test list display, create form, delete confirmation

---

## Step 9 — Settings Page + Change Password

**Features covered:** Original #7 and #8

**What:**
1. A "Settings" card appears on both the student home page and manager home page
2. Clicking it navigates to a new `/settings` route
3. The Settings page has a two-column layout designed for extensibility: a left sidebar with category links and a main content area. Currently only one category: "Account"
4. Under "Account": a "Change Password" form requiring current password, new password, and confirm new password

**Backend changes:**
- `POST /auth/change-password` endpoint:
  - Body: `{ current_password: str, new_password: str }`
  - Verify current password against stored hash; return 400 if wrong
  - Validate new password min length (8 chars)
  - Hash and store new password
  - Returns 200 on success

**Frontend changes:**
- `App.tsx`: Add `settings` to the route list
- `UserHomeView.tsx`: Add a "Settings" card
- `ManagerHomeView.tsx`: Add a "Settings" card
- New `SettingsView.tsx`:
  - Two-panel layout: left sidebar + main panel (CSS-based, using design tokens, styled per style guide)
  - Left sidebar: navigation links for settings categories. Currently one: "Account"
  - Main panel: renders the selected category's content
  - "Account" category: Change Password form
    - Fields: Current Password, New Password, Confirm New Password
    - Client-side validation: new password == confirm, min 8 chars
    - Submit → `POST /auth/change-password` → success/error feedback
  - The layout should leave room for future sidebar categories (e.g., "Notifications", "Appearance") without structural changes

**Note on extensibility:** The sidebar + main panel pattern should be implemented as a small reusable layout within SettingsView. Future settings categories can be added by appending to the sidebar nav and adding a corresponding content component.

**Testing:**
- Backend: test change-password endpoint; wrong current password returns 400; new password too short returns 400
- Frontend: test Settings card navigates to settings route; test form validation; test success/error display

---

## Cross-Cutting Concerns

### Style guide compliance
All new UI components must use the CSS design system documented in `docs/style-guide.md`. CSS goes in `frontend/src/styles/`, imported via `index.css`. No inline styles.

### TDD workflow
All steps must follow the TDD workflow in `CLAUDE.md`: write tests first, confirm red, implement, confirm green, run full suite.

### Commit authorship
All commits must use `--author="Claude_Bot <claude_bot@anthropic.com>"`.

### PROGRESS.md
Each step should update `PROGRESS.md` before stopping.

### Protocol mirroring
Any change to `backend/src/aibil/ws/protocol.py` must be mirrored in `frontend/src/lib/protocol.ts`.
