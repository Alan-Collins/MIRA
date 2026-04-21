# Step 4 — Session Archiving Infrastructure

## Context

You are working on the AIBiL Learn project, an educational web app where students practice CS concepts by interacting with AI personas. The backend is FastAPI + SQLite (Python, `uv`), the frontend is React 19 + Vite + TypeScript (`npm`). Communication uses WebSocket over `/ws`.

Read `CLAUDE.md` before starting. It contains non-negotiable rules about TDD workflow, testing conventions, commit authorship, style guide compliance, and PROGRESS.md updates.

## Your task

Currently, when a student clicks "Clear Chat", their conversation history is **permanently deleted** from the database. This needs to change: conversation history must be **archived** (preserved in the database) so it can be used for session summaries in a future step (Step 7 of the Roadmap).

This step introduces the data model and protocol machinery for archiving. The actual UI flows that use this machinery are implemented in Steps 5 and 6 — **do not change the "Clear Chat" button behaviour as seen by the user in this step**. This step is purely infrastructure.

## First step

Create a `TASKS.md` file in the project root to track your progress. Break the work into discrete sub-tasks and check them off as you complete each one.

## Implementation details

### 1. Database migrations

In `backend/src/aibil/storage/sqlite.py`, the `_apply_migrations()` method adds columns via `ALTER TABLE` statements wrapped in try/except (so they are idempotent). Add the following three migrations to the existing list:

```python
"ALTER TABLE sessions ADD COLUMN exercise_id INTEGER",
"ALTER TABLE sessions ADD COLUMN archived INTEGER DEFAULT 0",
"ALTER TABLE sessions ADD COLUMN archive_reason TEXT",
```

- `exercise_id` — links the session to the exercise that was active when the session started. No foreign key constraint (the exercise may be deleted later; the session record should survive).
- `archived` — `0` = active, `1` = archived.
- `archive_reason` — a short string indicating why the session was archived: `'student_reset'`, `'exercise_reset'`, `'exercise_edit'`, etc.

### 2. `Session` dataclass

In `backend/src/aibil/storage/base.py`, update the `Session` dataclass to include the new fields with defaults so existing code continues to work:

```python
@dataclass
class Session:
    conv_id: str
    kind: str
    parent_conv_id: str | None = None
    user_id: str | None = None
    created_at: str = ""
    exercise_id: int | None = None
    archived: bool = False
    archive_reason: str | None = None
```

### 3. New `SqliteRepository` methods

In `backend/src/aibil/storage/sqlite.py`, add:

**`set_session_exercise(conv_id: str, exercise_id: int) -> None`**
```sql
UPDATE sessions SET exercise_id = ? WHERE conv_id = ?
```

**`archive_session(conv_id: str, reason: str) -> None`**
```sql
UPDATE sessions SET archived = 1, archive_reason = ? WHERE conv_id = ?
```

**`get_active_sessions_for_exercise(exercise_id: int) -> list[Session]`**
```sql
SELECT conv_id, kind, parent_conv_id, user_id, created_at, exercise_id, archived, archive_reason
FROM sessions
WHERE exercise_id = ? AND archived = 0
```

### 4. Update `ensure_session` and `get_session`

Update the `SELECT` in `get_session` and `ensure_session` to return the new columns so `Session` objects are fully populated. The INSERT in `ensure_session` does not need to set the new columns (they default to NULL/0).

### 5. Update `ChatService.on_join`

In `backend/src/aibil/orchestration/chat_service.py`, after calling `ensure_session`, record the exercise_id on the session:

```python
if kind == "student" and self._exercise_repo is not None:
    exercise = await self._exercise_repo.get_active("ta_office_hours")
    self._session_exercise[conv_id] = exercise
    if exercise is not None:
        await self._repo.set_session_exercise(conv_id, exercise.id)
elif kind == "pair_coder" and self._exercise_repo is not None:
    exercise = await self._exercise_repo.get_active("pair_coding")
    self._session_exercise[conv_id] = exercise
    if exercise is not None:
        await self._repo.set_session_exercise(conv_id, exercise.id)
```

### 6. Update `ChatService.on_chat_cleared`

Currently this calls `clear_messages(conv_id)` which **deletes** messages. Change it to call `archive_session(conv_id, 'student_reset')` instead. Do NOT delete the messages.

Add a TODO comment:
```python
# TODO(step7-roadmap): When session summarization is implemented, trigger an
# async summary job here before archiving. See docs/prompts/summarize_session.md.
```

Still emit `TerminalClear` and `CodeClear` to the client as before. Do NOT remove the conv_id from `_session_exercise` or `_code_state` here — the client will join with a new conv_id immediately after (implemented in Steps 5 and 6).

### 7. Add `ArchiveSession` client → server WS message

In `backend/src/aibil/ws/protocol.py`, add a new client message type:

```python
class ArchiveSession(BaseModel):
    type: Literal["archive_session"] = "archive_session"
    conv_id: str
    reason: str = "student_reset"
```

Add `ArchiveSession` to the `ClientMessage` union (the `Annotated[Union[...], Field(discriminator="type")]`).

In `backend/src/aibil/ws/handler.py`, add handling for `ArchiveSession` messages — call a new `ChatService.on_archive_session(conv_id, reason)` method.

In `ChatService`, add:
```python
async def on_archive_session(self, conv_id: str, reason: str) -> None:
    await self._repo.archive_session(conv_id, reason)
    # Clean up in-memory state for the archived session
    self._code_state.pop(conv_id, None)
    self._session_exercise.pop(conv_id, None)
    # TODO(step7-roadmap): trigger summary job here.
```

### 8. Mirror protocol change in frontend

In `frontend/src/lib/protocol.ts`, add the `ArchiveSession` client message type to the protocol discriminated union:

```typescript
export type ArchiveSession = {
  type: 'archive_session';
  conv_id: string;
  reason?: string;
};
```

Add it to the `ClientMessage` union type. The actual sending of this message is implemented in Steps 5 and 6.

### 9. `ConversationRepository` interface update

If `backend/src/aibil/storage/base.py` has a `ConversationRepository` abstract base class or protocol, add the three new methods to it so tests and future implementations stay in sync.

## TDD workflow

Follow the TDD process in `CLAUDE.md`. Write tests first; confirm they fail; implement; confirm they pass; run full suite.

**Backend tests (`backend/tests/`):**

- Test `set_session_exercise` updates the exercise_id on the session
- Test `archive_session` sets `archived=1` and `archive_reason` on the session
- Test `get_active_sessions_for_exercise` returns only non-archived sessions for the given exercise_id
- Test `get_active_sessions_for_exercise` does NOT return archived sessions
- Test `on_chat_cleared` no longer deletes messages — messages are still present in the DB after clearing
- Test `on_chat_cleared` marks the session as archived with reason `'student_reset'`
- Test `on_join` sets `exercise_id` on the session when an active exercise exists
- Test `on_archive_session` archives the session and removes it from in-memory state

Run: `cd backend && uv run pytest`

**Frontend tests:** No new frontend tests beyond verifying `protocol.ts` compiles cleanly (TypeScript). The `ArchiveSession` type will be tested in Steps 5 and 6.

## Commits

Use `--author="Claude_Bot <claude_bot@anthropic.com>"`. Example:

```
feat: add session archiving infrastructure (DB schema, repository methods, WS protocol)
```

## Before stopping

- Update `PROGRESS.md`
- All backend tests pass: `cd backend && uv run pytest`
- TypeScript compiles without errors: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm run build`
