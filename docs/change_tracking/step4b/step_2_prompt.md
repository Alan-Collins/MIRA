# Step 2 — Leave Exercise Button

## Context

You are working on the AIBiL Learn project, an educational web app where students practice CS concepts by interacting with AI personas. The backend is FastAPI + SQLite (Python, `uv`), the frontend is React 19 + Vite + TypeScript (`npm`). Communication uses WebSocket.

Read `CLAUDE.md` before starting. It contains non-negotiable rules about TDD workflow, testing conventions, commit authorship, style guide compliance, and PROGRESS.md updates.

## Your task

Add a **"Leave Exercise"** button visible in **all exercise views** — both the TA Office Hours view (`MainView.tsx`) and the Pair Coding view (`PairCodingView.tsx`). Clicking the button navigates the user back to the `user-home` route.

**Important design decision:** The button always navigates to `user-home`, even when a manager is impersonating a student. The manager returns to manager-home only by explicitly clicking the "stop impersonating" control, not via Leave Exercise.

## First step

Create a `TASKS.md` file in the project root to track your progress. Break the work into discrete sub-tasks and check them off as you complete each one.

## Implementation details

### Where to add the button

Look at the `TopBar` component — it is already used in both `MainView.tsx` and `PairCodingView.tsx`. The Leave Exercise button should be placed in the `TopBar` so it appears consistently in both views without duplicating code.

Read `TopBar` and understand its current props/structure before modifying it. If the TopBar does not have a natural place for a navigation button, add it as a clearly labelled prop (e.g., `onLeave?: () => void`).

### Navigation

Navigation in this project uses a custom event:
```typescript
window.dispatchEvent(new CustomEvent('aibil:navigate', { detail: 'user-home' }))
```

The Leave button's click handler should dispatch this event with `'user-home'`.

### No confirmation needed

Clicking Leave should navigate immediately — no confirmation dialog. The student can return to the exercise later.

### Styling

Follow the design system in `docs/style-guide.md`. Use existing button/link styles. The button should be visually distinct from the "Supervisor" and "Clear Chat" buttons already in TopBar but should not be the most prominent element — it is a navigation affordance, not a primary action.

## TDD workflow

Follow the TDD process in `CLAUDE.md`:

1. Write tests first
2. Confirm tests fail (red)
3. Implement
4. Confirm tests pass (green)
5. Run full suite to check for regressions

**Frontend tests:**
- Test that the Leave Exercise button renders in `MainView`
- Test that the Leave Exercise button renders in `PairCodingView`
- Test that clicking the button dispatches `aibil:navigate` with value `'user-home'`

**No backend changes** — this step is frontend-only.

Run frontend tests with: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

## Commits

Use `--author="Claude_Bot <claude_bot@anthropic.com>"`. Example:

```
feat: add Leave Exercise button to TA and pair coding views
```

## Before stopping

- Update `PROGRESS.md`
- Ensure all tests pass
