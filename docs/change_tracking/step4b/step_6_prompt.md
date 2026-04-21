# Step 6 — "Start Again" for Pair Coding and Archive-Based "Clear Chat" for TA

## Prerequisites

This step requires:
- **Step 4** (Session Archiving Infrastructure) — `archive_session`, `ArchiveSession` WS message, `on_archive_session` in ChatService
- **Step 5** (Exercise-Session Lifecycle) — `freshConvId` and `getOrCreateConvId` in `convId.ts`

## Context

You are working on the AIBiL Learn project, an educational web app where students practice CS concepts by interacting with AI personas. The backend is FastAPI + SQLite (Python, `uv`), the frontend is React 19 + Vite + TypeScript (`npm`). Communication uses WebSocket over `/ws`.

Read `CLAUDE.md` before starting. It contains non-negotiable rules about TDD workflow, testing conventions, commit authorship, style guide compliance, and PROGRESS.md updates.

## Your task

1. Add a **"Start Again"** button to the Pair Coding view. Clicking it archives the current session and begins a completely fresh conversation (new conv_id, empty code, empty chat, no prior history sent to AI).

2. Update the **"Clear Chat"** button in the TA Office Hours view to use the same archive-and-fresh-session flow rather than the current message deletion approach.

The important distinction: previously "Clear Chat" deleted messages from the database. After this step, both actions **preserve** the conversation in the database (so it can be summarised in a future roadmap step) and start a brand-new session.

## First step

Create a `TASKS.md` file in the project root to track your progress.

---

## Implementation details

### The archive-and-fresh flow

Both "Start Again" (pair coding) and updated "Clear Chat" (TA) follow the same steps:

1. User clicks the button
2. Confirmation dialog: "Are you sure? Your current session will be archived and a new session will start."
3. If confirmed:
   a. Send `archive_session` WebSocket message: `{ type: 'archive_session', conv_id: currentConvId, reason: 'student_reset' }`
   b. Fetch the current active exercise to get fresh exercise data (needed for `freshConvId`)
   c. Call `freshConvId(kind, activeExercise)` to generate a new conv_id and update localStorage
   d. Clear local state: chat messages, code content, terminal output
   e. Send `join` WS message with the new conv_id
4. The server creates a new session; for pair coding, starter code is re-sent

### "Start Again" button — `PairCodingView.tsx`

- Add a "Start Again" button. Position it near the top of the view or in the TopBar (be consistent with where the TopBar "Clear Chat" button is positioned in MainView)
- Style per `docs/style-guide.md` — a secondary or warning-style button
- Implement the archive-and-fresh flow above

Add a TODO comment in the handler:
```typescript
// TODO(step7-roadmap): When session summarization is implemented, the archive
// step should also trigger an async summary job via the backend.
// See docs/prompts/summarize_session.md and docs/Roadmap.md step 7.
```

### Updated "Clear Chat" — `MainView.tsx`

- The "Clear Chat" button already exists; update its handler to use the archive-and-fresh flow above instead of the current approach (which sends a `chat_cleared` WS message that causes the backend to delete messages)
- The confirmation dialog text can be updated to reflect the archiving behaviour: "Are you sure? Your chat history will be saved and a new session will start."

Add the same TODO comment:
```typescript
// TODO(step7-roadmap): When session summarization is implemented, the archive
// step should also trigger an async summary job via the backend.
// See docs/prompts/summarize_session.md and docs/Roadmap.md step 7.
```

### What NOT to change

- Do **not** remove the `ChatCleared` WS message type or the backend `on_chat_cleared` handler. The supervisor view may still use it, and existing tests may depend on it.
- Do **not** delete the `clear_messages` method from the repository — it may still be needed.
- The backend `on_chat_cleared` now calls `archive_session` (changed in Step 4). Leave this as is.

### WS reconnection behaviour

When the frontend sends `join` with the new conv_id, the backend creates a fresh session. For pair coding, `on_join` sends the starter code (if any) as a `code_update` message. The frontend should display the starter code as the initial code state for the new session.

Verify that the existing `on_join` flow correctly handles this — it should already work since the new conv_id has no history and the exercise still has its starter code.

---

## TDD workflow

Follow the TDD process in `CLAUDE.md`.

**Frontend tests:**
- Test that clicking "Start Again" in PairCodingView triggers a confirmation dialog
- Test that confirming sends `archive_session` WS message with correct conv_id
- Test that a new conv_id is generated after confirmation
- Test that `join` is sent with the new conv_id
- Test that the chat panel is cleared after restart
- Test that the code panel is cleared after restart
- Test that the terminal is cleared after restart
- Test that cancelling the dialog makes no changes

- Test that "Clear Chat" in MainView now sends `archive_session` instead of `chat_cleared`
- Test that a new conv_id is generated and `join` is sent with the new one
- Test that the chat panel is cleared after

Run frontend tests: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

**Backend tests:** No new backend tests required (the backend changes were in Step 4). Verify existing tests still pass: `cd backend && uv run pytest`

## Commits

Use `--author="Claude_Bot <claude_bot@anthropic.com>"`. Examples:

```
feat: add Start Again button to pair coding with archive-based reset
feat: update Clear Chat in TA to archive session instead of deleting messages
```

## Before stopping

- Update `PROGRESS.md`
- All tests pass
