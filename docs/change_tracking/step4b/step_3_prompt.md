# Step 3 — Filter CODE CHANGE Messages from Pair Coding Chat Display

## Context

You are working on the AIBiL Learn project, an educational web app where students practice CS concepts by interacting with AI personas. The backend is FastAPI + SQLite (Python, `uv`), the frontend is React 19 + Vite + TypeScript (`npm`). Communication uses WebSocket.

Read `CLAUDE.md` before starting. It contains non-negotiable rules about TDD workflow, testing conventions, commit authorship, style guide compliance, and PROGRESS.md updates.

## Your task

In the Pair Coding view (`PairCodingView.tsx`), when the user edits code, the frontend sends a chat message to the backend in the format:

```
[CODE CHANGE]
<optional user commentary>
```python
<code content>
```
```

This message is currently displayed in the chat panel, which clutters the conversation. The message **must still be sent** to the backend (the AI pair coding partner needs to see the code changes), but it **must not be shown** in the chat panel rendered to the user.

## First step

Create a `TASKS.md` file in the project root to track your progress.

## Implementation details

### Where the filtering should happen

Read `PairCodingView.tsx` carefully. Identify:
1. Where outgoing messages are sent to the WebSocket (the `[CODE CHANGE]` message construction)
2. Where incoming messages from the server are appended to the chat history for display

The filtering has two parts:

**Part A — Outgoing messages:** When the frontend constructs and sends a `[CODE CHANGE]` message, do NOT append it to the local chat history. The message is still sent to the server via WebSocket. Only the display is suppressed.

**Part B — Incoming echo (if applicable):** If the server echoes back user messages through the `history_snapshot` on reconnect, messages starting with `[CODE CHANGE]` in the history should also be filtered from display. Check how `history_snapshot` messages are seeded into the chat history hook (`useChatHistory`) and apply the same filter there.

### Filter predicate

A message should be filtered from display if its `content` starts with `[CODE CHANGE]`. Use a helper constant or function to centralise this check so it is not duplicated:

```typescript
const isCodeChangeMessage = (content: string) => content.startsWith('[CODE CHANGE]');
```

### What NOT to change

- Do not change how `[CODE CHANGE]` messages are constructed or sent to the server
- Do not change the backend at all — this is a frontend-only change
- Do not filter these messages in the `useChatHistory` hook itself — apply the filter in `PairCodingView.tsx` so the hook remains general

## TDD workflow

Follow the TDD process in `CLAUDE.md`:

1. Write tests first
2. Confirm tests fail (red)
3. Implement
4. Confirm tests pass (green)
5. Run full suite to check for regressions

**Frontend tests for `PairCodingView.tsx` (or a test file if one already exists):**
- Test that sending a code change does NOT add a `[CODE CHANGE]` entry to the displayed messages
- Test that a normal chat message IS added to the displayed messages
- Test that `[CODE CHANGE]` messages in a `history_snapshot` are filtered from display on reconnect
- Test that non-CODE-CHANGE messages in a `history_snapshot` are NOT filtered

Run frontend tests with: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

## Commits

Use `--author="Claude_Bot <claude_bot@anthropic.com>"`. Example:

```
fix: hide CODE CHANGE messages from pair coding chat panel
```

## Before stopping

- Update `PROGRESS.md`
- Ensure all tests pass
