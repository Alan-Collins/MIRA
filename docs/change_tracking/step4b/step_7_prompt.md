# Step 7 — Manager Control of Student Reset

## Prerequisites

This step requires:
- **Step 6** — The "Start Again" button (pair coding) and the updated "Clear Chat" button (TA) must already exist, since this step controls their availability.

## Context

You are working on the AIBiL Learn project, an educational web app where students practice CS concepts by interacting with AI personas. The backend is FastAPI + SQLite (Python, `uv`), the frontend is React 19 + Vite + TypeScript (`npm`). Communication uses WebSocket over `/ws`.

Read `CLAUDE.md` before starting. It contains non-negotiable rules about TDD workflow, testing conventions, commit authorship, style guide compliance, and PROGRESS.md updates.

## Your task

Add a per-exercise setting **`allow_student_reset`** (boolean, default `true`). When set to `false` by the manager:
- The "Clear Chat" button in the TA Office Hours view is **visually disabled**
- The "Start Again" button in the Pair Coding view is **visually disabled**
- Both disabled buttons show a tooltip: `"This option has been turned off for this exercise by the exercise manager."`

Students have no way to reset their conversation when this setting is off.

## First step

Create a `TASKS.md` file in the project root to track your progress. Whenever you update your todo list you **MUST** also update `TASKS.md`.

---

## Implementation details

### 1. Database migration

In `backend/src/aibil/storage/sqlite.py`, add to `_apply_migrations()`:

```python
"ALTER TABLE exercises ADD COLUMN allow_student_reset INTEGER DEFAULT 1",
```

### 2. `Exercise` dataclass

In `backend/src/aibil/storage/exercise_repository.py`, add `allow_student_reset: bool = True` to the `Exercise` dataclass.

Update the repository's `get`, `list_by_kind`, `create`, and `update` methods to read/write this field. The column defaults to `1` (true) so existing exercises automatically allow reset.

### 3. Exercise API

In `backend/src/aibil/exercise/routes.py`:

- Add `allow_student_reset: bool = True` to `CreateExerciseRequest`
- Add `allow_student_reset: bool | None = None` to `UpdateExerciseRequest` (optional field so existing clients don't break)
- Add `allow_student_reset: bool` to `ExerciseResponse`
- Update `ExerciseResponse.from_exercise()` to map the new field
- Update `create_exercise` handler to pass `allow_student_reset` to `repo.create()`

### 4. Exercise config form — frontend

In `frontend/src/views/ExerciseConfigView.tsx`:

Add a checkbox to **both** the TA Office Hours and Pair Coding exercise create and edit forms:

```
[ ] Allow students to reset their session
```

Default: checked (true). The label should be clear to a manager: "When enabled, students can clear their chat history and start a new session. When disabled, the reset option is hidden."

Map this checkbox to the `allow_student_reset` field in the create/update request body.

### 5. Disable reset buttons when not allowed

The active exercise is already fetched in both `MainView.tsx` and `PairCodingView.tsx`. Add a check:

**`MainView.tsx` — "Clear Chat" button:**
```tsx
<button
  onClick={handleClearChat}
  disabled={activeExercise?.allow_student_reset === false}
  title={
    activeExercise?.allow_student_reset === false
      ? 'This option has been turned off for this exercise by the exercise manager.'
      : undefined
  }
>
  Clear Chat
</button>
```

The `title` attribute creates the hover tooltip on desktop. Style the disabled state using the existing CSS disabled styles from the style guide — do not add custom inline styles.

**`PairCodingView.tsx` — "Start Again" button:** Same pattern.

If `activeExercise` is null (exercise not yet loaded or no active exercise), the button should remain in its default state (enabled or hidden — consistent with existing behaviour when no exercise is active).

### 6. TypeScript type update

Update the `Exercise` or `ExerciseResponse` TypeScript type in the frontend (wherever it is defined, likely in a `types.ts` or inlined in the fetch call) to include `allow_student_reset: boolean`.

---

## TDD workflow

Follow the TDD process in `CLAUDE.md`.

**Backend tests:**
- Test `create_exercise` with `allow_student_reset=false` persists the value correctly
- Test `update_exercise` can change `allow_student_reset`
- Test `ExerciseResponse` includes `allow_student_reset`
- Test `GET /exercises/active` returns `allow_student_reset` for students to read

**Frontend tests:**
- Test "Clear Chat" button in MainView is disabled when `activeExercise.allow_student_reset === false`
- Test "Clear Chat" button in MainView is enabled when `activeExercise.allow_student_reset === true`
- Test the disabled button's `title` attribute contains the expected message
- Test "Start Again" button in PairCodingView is disabled when `allow_student_reset === false`
- Test the exercise create form includes the `allow_student_reset` checkbox
- Test the exercise edit form pre-populates `allow_student_reset` from the existing exercise

Run backend tests: `cd backend && uv run pytest`
Run frontend tests: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

## Commits

Use `--author="Claude_Bot <claude_bot@anthropic.com>"`. Example:

```
feat: add allow_student_reset exercise setting and disable reset buttons accordingly
```

## Before stopping

- Update `PROGRESS.md`
- All tests pass
