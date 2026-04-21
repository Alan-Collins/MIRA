# Step 1 — Deactivate Exercise Button

## Context

You are working on the AIBiL Learn project, an educational web app where students practice CS concepts by interacting with AI personas. The backend is FastAPI + SQLite (Python, `uv`), the frontend is React 19 + Vite + TypeScript (`npm`). Communication uses WebSocket.

Read `CLAUDE.md` before starting. It contains non-negotiable rules about TDD workflow, testing conventions, commit authorship, style guide compliance, and PROGRESS.md updates.

## Your task

Add a **Deactivate** button to the exercise configuration view. This button appears only for exercises that are currently **active** (`is_active === true`). Clicking it deactivates the exercise without deleting it — the exercise remains in the database with `is_active = false`.

This is separate from the existing **Delete** button (which removes the exercise entirely) and the existing **Activate** button (which only appears for inactive exercises).

## First step

Create a `TASKS.md` file in the project root to track your progress. Break the work into discrete sub-tasks and check them off as you complete each one. Keep it up to date throughout the session.

## Implementation details

### Backend

**File:** `backend/src/aibil/exercise/routes.py`

Add a new endpoint following the exact pattern of the existing `POST /exercises/{id}/activate`:

```
POST /exercises/{id}/deactivate
```

- Requires manager role (use `require_role("manager")` dependency)
- Fetch exercise by ID; return 404 if not found
- Call `repo.update(exercise_id, is_active=False)` — the existing `update()` method already supports this
- Return the updated `ExerciseResponse`

No database schema changes needed — `is_active` already exists.

### Frontend

**File:** `frontend/src/views/ExerciseConfigView.tsx`

In the exercise list, each exercise card/row has an "Activate" button (shown when `is_active === false`). Add a "Deactivate" button that:
- Is shown only when `exercise.is_active === true`
- On click: shows a brief confirmation (e.g., `window.confirm` or a simple inline dialog — follow whatever confirmation pattern is already in use in this file for Delete)
- Calls `POST /exercises/{id}/deactivate`
- On success: refreshes the exercise list

The button styling should follow the design system in `docs/style-guide.md`. Use existing button classes from the style guide rather than inventing new ones. A secondary or warning-style button is appropriate.

## TDD workflow

Follow the TDD process in `CLAUDE.md`:

1. Write tests first
2. Confirm tests fail (red)
3. Implement
4. Confirm tests pass (green)
5. Run full suite to check for regressions

**Backend tests** (`backend/tests/`):
- Test `POST /exercises/{id}/deactivate` returns the updated exercise with `is_active=false`
- Test 404 when exercise does not exist
- Test that an already-inactive exercise can be deactivated without error (idempotent)
- Test that only managers can call the endpoint (401/403 for non-manager)

Run backend tests with: `cd backend && uv run pytest`

**Frontend tests** (alongside the component):
- Test that the Deactivate button appears for active exercises
- Test that the Deactivate button does NOT appear for inactive exercises
- Test that clicking Deactivate calls the correct API endpoint
- Test that the exercise list refreshes after deactivation

Run frontend tests with: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

## Commits

Use `--author="Claude_Bot <claude_bot@anthropic.com>"`. Write a concise subject line. Example:

```
feat: add deactivate endpoint and button for exercises
```

## Before stopping

- Update `PROGRESS.md` to mark this step complete and indicate the next step
- Ensure all tests pass (`uv run pytest` and `npm test`)
