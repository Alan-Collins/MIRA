# Step 5 — Exercise-Session Lifecycle and Edit Warning/Reset

## Prerequisites

This step requires Step 4 (Session Archiving Infrastructure) to be fully complete. The `exercise_id`, `archived`, and `archive_reason` columns must exist on the `sessions` table, and the `archive_session`, `set_session_exercise`, and `get_active_sessions_for_exercise` repository methods must exist.

## Context

You are working on the AIBiL Learn project, an educational web app where students practice CS concepts by interacting with AI personas. The backend is FastAPI + SQLite (Python, `uv`), the frontend is React 19 + Vite + TypeScript (`npm`). Communication uses WebSocket over `/ws`.

Read `CLAUDE.md` before starting. It contains non-negotiable rules about TDD workflow, testing conventions, commit authorship, style guide compliance, and PROGRESS.md updates.

## Your task

Implement two tightly coupled features:

1. **Exercise-session association:** Each student's conversation is now tied to a specific version of a specific exercise. When the active exercise changes (different exercise or same exercise after an edit), the student automatically gets a fresh conversation. If the exercise is deactivated and later reactivated without being edited, the student resumes their previous conversation.

2. **Exercise edit warning and live reset:** When a manager edits an exercise that students have already started, a warning is shown. If the manager confirms, all active student sessions for that exercise are archived and connected students receive a live WebSocket notification prompting them to start fresh.

## First step

Create a `TASKS.md` file in the project root to track your progress. This is a complex step — break it into sub-tasks and check them off.

---

## Sub-feature A: Frontend localStorage restructure

### Current state

`frontend/src/lib/convId.ts` stores a single conv_id per exercise kind:
- `localStorage['aibil:main:conv_id']` — a single `main-xxxxx` string
- `localStorage['aibil:pair:conv_id']` — a single `pair-xxxxx` string

### New state

Replace these with a **keyed map** per exercise kind. The key encodes both the exercise's identity and its version (last edit time):

```
localStorage['aibil:sessions:ta_office_hours'] = JSON string of { [exerciseKey: string]: string }
localStorage['aibil:sessions:pair_coding']      = JSON string of { [exerciseKey: string]: string }
```

Where `exerciseKey = `${exercise.id}_${exercise.updated_at}``

### New `convId.ts` API

Rewrite `frontend/src/lib/convId.ts` to export:

```typescript
type ExerciseRef = { id: number; updated_at: string };

// Returns the correct conv_id for this exercise version.
// Creates a new one if this exercise version has never been seen.
// Reuses the existing one if this exact exercise version was seen before.
export function getOrCreateConvId(kind: 'ta_office_hours' | 'pair_coding', exercise: ExerciseRef): string

// Unconditionally generates a NEW conv_id for this exercise version,
// overwriting any previously stored one. Used for "Start Again" / "Reset".
export function freshConvId(kind: 'ta_office_hours' | 'pair_coding', exercise: ExerciseRef): string

// Returns true if there is any stored session for this exercise.id
// that was created for a DIFFERENT updated_at (i.e., the exercise was edited
// since the student last used it).
export function exerciseWasUpdatedSinceLastSession(kind: 'ta_office_hours' | 'pair_coding', exercise: ExerciseRef): boolean
```

Keep `getSupervisorConvId()` unchanged (supervisor sessions do not need exercise-keyed storage).

The internal storage key format:
- `aibil:sessions:ta_office_hours`
- `aibil:sessions:pair_coding`

The conv_id prefix:
- TA Office Hours: `main-`
- Pair Coding: `pair-`

### Update exercise views to use new convId API

**`frontend/src/views/MainView.tsx`:**
1. Already fetches the active exercise. Change the timing: fetch the active exercise FIRST, then determine the conv_id using `getOrCreateConvId('ta_office_hours', activeExercise)`.
2. If `exerciseWasUpdatedSinceLastSession(...)` returns true before calling `getOrCreateConvId`, show a notification banner: "This exercise has been updated since your last session. A new session has been started." (The banner can be a simple dismissible info message at the top of the chat panel, styled per the style guide.)
3. If no active exercise → show a "No active exercise" state in the view (already handled? check existing code).

**`frontend/src/views/PairCodingView.tsx`:** Same changes.

---

## Sub-feature B: Active session count endpoint

### Backend

Add to `backend/src/aibil/exercise/routes.py`:

```
GET /exercises/{id}/session-count
```

- Requires manager role
- Returns `{ "active_count": int }`
- Uses `get_active_sessions_for_exercise(exercise_id)` from the repository (added in Step 4)

---

## Sub-feature C: Edit warning in ExerciseConfigView

### Frontend (`frontend/src/views/ExerciseConfigView.tsx`)

When the manager clicks **Save** on an exercise edit form:

1. Call `GET /exercises/{id}/session-count`
2. If `active_count > 0`: show a confirmation modal (not just `window.confirm` — use a proper modal following the modal pattern in `docs/style-guide.md`):
   > "**{N} student(s)** have active sessions for this exercise. Saving your changes will archive their current sessions and they will start a new session next time they open the exercise. Do you want to continue?"
   - Button: "Save and Reset Sessions" (primary/warning)
   - Button: "Cancel" (secondary)
3. If the user confirms → proceed to submit the exercise edit as normal
4. If the user cancels → close the modal, return to the edit form with no changes lost

---

## Sub-feature D: Backend session archiving and live WebSocket notification on exercise edit

### New server → client WebSocket message

In `backend/src/aibil/ws/protocol.py`, add:

```python
class ExerciseReset(BaseModel):
    type: Literal["exercise_reset"] = "exercise_reset"
    message: str = "This exercise has been updated by your manager. Your session has been archived."
```

Add `ExerciseReset` to the `ServerMessage` union.

Mirror in `frontend/src/lib/protocol.ts`:
```typescript
export type ExerciseReset = {
  type: 'exercise_reset';
  message: string;
};
```
Add to `ServerMessage` union.

### Backend: exercise PUT endpoint

In `backend/src/aibil/exercise/routes.py`, update the `PUT /exercises/{id}` handler:

After saving the exercise (calling `repo.update(...)`):
1. Fetch all active sessions: `sessions = await conv_repo.get_active_sessions_for_exercise(exercise_id)`
2. For each session: `await conv_repo.archive_session(session.conv_id, 'exercise_edit')`
3. Call `await chat_service.notify_exercise_reset(exercise_id)` to push live WS notifications

The route handler needs access to both `conv_repo` and `chat_service`. Add these to `request.app.state`. In `backend/src/aibil/server.py`, the `app.state` already has `exercise_repo`. Verify what else is on `app.state` and add `conv_repo` and `chat_service` if not already there.

Add helper functions in `routes.py`:
```python
def _conv_repo(request: Request):
    return request.app.state.conv_repo

def _chat_service(request: Request):
    return request.app.state.chat_service
```

### `ChatService.notify_exercise_reset`

Add to `backend/src/aibil/orchestration/chat_service.py`:

```python
async def notify_exercise_reset(self, exercise_id: int) -> None:
    from ..ws.protocol import ExerciseReset
    msg = ExerciseReset()
    for conv_id, exercise in list(self._session_exercise.items()):
        if exercise is not None and exercise.id == exercise_id:
            await self._conns.send(conv_id, msg)
```

Read the `ConnectionManager` in `backend/src/aibil/ws/connection_manager.py` to understand how to send to a specific conv_id.

### Frontend: handle `exercise_reset` in exercise views

In both `MainView.tsx` and `PairCodingView.tsx`, handle the incoming `exercise_reset` WS message:

1. Show a modal: "This exercise has been updated by your manager. Your current session has been archived. Click below to start a new session."
   - Button: "Start New Session" (primary)
   - No cancel option (they must start fresh)
2. On button click:
   - Call `freshConvId(kind, updatedExercise)` to generate a new conv_id for the updated exercise
   - The exercise's `updated_at` has just changed — fetch the updated exercise from `GET /exercises/active?kind=...` to get the new `updated_at` before calling `freshConvId`
   - Clear local chat/code/terminal state
   - Send `join` WS message with new conv_id

---

## TDD workflow

Follow the TDD process in `CLAUDE.md`. This step has many components — write tests for each sub-feature before implementing it.

**Backend tests:**
- Test `GET /exercises/{id}/session-count` returns correct count for active sessions
- Test `GET /exercises/{id}/session-count` excludes archived sessions
- Test `PUT /exercises/{id}` archives all active sessions for the exercise after saving
- Test `notify_exercise_reset` sends `exercise_reset` WS message to sessions for the given exercise
- Test `notify_exercise_reset` does NOT send to sessions for a different exercise

**Frontend tests:**
- Test `getOrCreateConvId` returns same conv_id when called twice for same exercise version
- Test `getOrCreateConvId` returns different conv_id for different exercise version of same exercise
- Test `freshConvId` always generates a new conv_id and overwrites the stored one
- Test `exerciseWasUpdatedSinceLastSession` returns true when exercise has a different updated_at than stored
- Test `exerciseWasUpdatedSinceLastSession` returns false for brand new exercise
- Test MainView shows "exercise updated" banner when `exerciseWasUpdatedSinceLastSession` is true
- Test ExerciseConfigView shows warning modal when session-count > 0
- Test ExerciseConfigView skips warning modal when session-count === 0

Run backend tests: `cd backend && uv run pytest`
Run frontend tests: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

## Commits

Use `--author="Claude_Bot <claude_bot@anthropic.com>"`. Commit each logical sub-feature separately if it makes the history cleaner. Examples:

```
feat: restructure convId localStorage to key sessions by exercise version
feat: add exercise session-count endpoint and edit warning modal
feat: archive student sessions and notify live on exercise edit
```

## Before stopping

- Update `PROGRESS.md`
- All tests pass
- TypeScript compiles: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm run build`
