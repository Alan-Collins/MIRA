# Step 5 — Supervisor Standalone Chat with Conversation History

## Overview

This step promotes the AI supervisor from a context-sensitive popup (only reachable mid-session from the TA Office Hours or Pair Coding views) to a first-class standalone interface. Students can now open Supervisor Chat directly from the home screen, have extended conversations without being anchored to a particular exercise session, and return to any prior conversation at any time to continue where they left off. The left-panel conversation list mirrors the Claude.ai UX: conversations are listed by most-recent-activity, receive auto-generated titles after the first exchange, and can be renamed inline.

The major work was split across four areas:

1. **Database and storage**: a new `conversation_title` column and three new repository methods for listing, auto-setting, and user-renaming conversation titles.
2. **Backend persona and routing**: a new `supervisor_standalone` kind with its own prompt template (no transcript, learning-profile-focused), a dedicated conv_id prefix, and an auto-title background task fired after the first exchange.
3. **HTTP endpoints**: `GET /conversations` (list by kind/user) and `PATCH /conversations/{conv_id}` (rename, owner-only).
4. **Frontend**: a `ConversationSidebar` component, a `SupervisorStandaloneView`, and the necessary routing/CSS wiring.

---

## Backend

### 1. Database Schema: `conversation_title` column

**File:** [backend/src/aibil/storage/schema.sql](../../../backend/src/aibil/storage/schema.sql)

A nullable `conversation_title TEXT` column was added to the `sessions` table. For fresh databases this is included in the `CREATE TABLE` statement:

```sql
CREATE TABLE IF NOT EXISTS sessions (
    conv_id             TEXT PRIMARY KEY,
    kind                TEXT NOT NULL,
    parent_conv_id      TEXT,
    user_id             TEXT,
    created_at          TEXT NOT NULL,
    conversation_title  TEXT,             -- NEW
    FOREIGN KEY (parent_conv_id) REFERENCES sessions(conv_id)
);
```

For existing databases, the column is added via the migration loop in `SqliteRepository._apply_migrations()`:

```python
"ALTER TABLE sessions ADD COLUMN conversation_title TEXT",
```

The `ALTER TABLE` is wrapped in a `try/except` that silently ignores the error if the column already exists, which is the established pattern in this codebase.

---

### 2. Storage Layer: `ConversationMeta` and new repository methods

**Files:** [backend/src/aibil/storage/base.py](../../../backend/src/aibil/storage/base.py), [backend/src/aibil/storage/sqlite.py](../../../backend/src/aibil/storage/sqlite.py)

A new `ConversationMeta` frozen dataclass was added alongside `Session` and `Message`:

```python
@dataclass(frozen=True)
class ConversationMeta:
    conv_id: str
    title: str | None
    created_at: str
    last_message_at: str | None
```

The `ConversationRepository` protocol was extended with three new methods:

```python
async def list_conversations(self, kind: str, user_id: str) -> list[ConversationMeta]: ...
async def set_conversation_title(self, conv_id: str, title: str) -> None: ...
async def update_conversation_title(self, conv_id: str, title: str, user_id: str) -> bool: ...
```

`list_conversations` uses a `LEFT JOIN` on `messages` to compute `last_message_at` per conversation, then orders by it descending (most recently active first). Conversations with no messages at all appear last, ordered by `created_at`:

```python
async def list_conversations(self, kind: str, user_id: str) -> list[ConversationMeta]:
    async with self._conn.execute(
        """
        SELECT s.conv_id, s.conversation_title, s.created_at,
               MAX(m.ts) AS last_message_at
        FROM sessions s
        LEFT JOIN messages m ON m.conv_id = s.conv_id
        WHERE s.kind = ? AND s.user_id = ? AND (s.archived = 0 OR s.archived IS NULL)
        GROUP BY s.conv_id
        ORDER BY last_message_at DESC NULLS LAST, s.created_at DESC
        """,
        (kind, user_id),
    ) as cur:
        rows = await cur.fetchall()
    return [ConversationMeta(conv_id=r[0], title=r[1], created_at=r[2], last_message_at=r[3])
            for r in rows]
```

`update_conversation_title` (used by the HTTP endpoint) checks ownership before delegating to `set_conversation_title` (used internally by the auto-title task):

```python
async def update_conversation_title(self, conv_id: str, title: str, user_id: str) -> bool:
    session = await self.get_session(conv_id)
    if session is None:
        return False
    if session.user_id != user_id:
        raise PermissionError(f"user {user_id!r} does not own conversation {conv_id!r}")
    await self.set_conversation_title(conv_id, title)
    return True
```

The separation of `set_conversation_title` (no auth, used by the background task) from `update_conversation_title` (auth-checked, used by the HTTP route) keeps the ownership check at the HTTP boundary where it belongs.

---

### 3. Persona and Registry: `supervisor_standalone` kind

**Files:** [backend/src/aibil/personas/supervisor.py](../../../backend/src/aibil/personas/supervisor.py), [backend/src/aibil/personas/registry.py](../../../backend/src/aibil/personas/registry.py), [docs/prompts/supervisor_standalone_persona.md](../../prompts/supervisor_standalone_persona.md)

A new builder function was added alongside the existing popup supervisor:

```python
def build_supervisor_persona() -> Persona:
    return Persona(name="supervisor", prompt_template="supervisor_persona")

def build_supervisor_standalone_persona() -> Persona:
    return Persona(name="supervisor_standalone", prompt_template="supervisor_standalone_persona")
```

The registry's `kind_for_conv_id` was updated to check `supervisor-standalone` **before** `supervisor` (since both start with `"supervisor"`, order matters):

```python
def kind_for_conv_id(conv_id: str) -> str:
    if conv_id.startswith("main"):
        return "student"
    if conv_id.startswith("supervisor-standalone"):   # NEW — must come before "supervisor"
        return "supervisor_standalone"
    if conv_id.startswith("supervisor"):
        return "supervisor"
    if conv_id.startswith("pair"):
        return "pair_coder"
    raise ValueError(f"no persona for conv_id {conv_id!r}")
```

The new kind is registered in `build_default_registry()`:

```python
def build_default_registry() -> PersonaRegistry:
    return PersonaRegistry({
        "student": build_student_persona(),
        "supervisor": build_supervisor_persona(),
        "supervisor_standalone": build_supervisor_standalone_persona(),  # NEW
        "pair_coder": build_pair_coder_persona("driver"),
    })
```

The standalone prompt template ([docs/prompts/supervisor_standalone_persona.md](../../prompts/supervisor_standalone_persona.md)) differs from the popup template in two key ways: it omits the student transcript entirely, and it includes a `{learning_profile}` slot instead. The learning profile slot is a placeholder for Step 7 (summarization pipeline); for now it is filled with a static string:

```
You are an academic supervisor helping a computer science student reflect on their
learning progress and deepen their understanding.

You have access to the student's learning profile summary below. Use it to
personalise your guidance — build on what they know, address recurring gaps, and
help them connect concepts across topics.

Student learning profile:

{learning_profile}

Guide the student by asking probing questions and offering explanations that build
understanding. Do not just give answers directly. Help the student develop the
ability to reason through problems independently.
```

---

### 4. Chat Service: `supervisor_standalone` branch and auto-title

**File:** [backend/src/aibil/orchestration/chat_service.py](../../../backend/src/aibil/orchestration/chat_service.py)

A new `elif kind == "supervisor_standalone":` branch was added to `on_chat_message`. Unlike the `supervisor` branch (which loads and renders a student transcript), the standalone branch renders the system prompt with a learning profile placeholder, calls the LLM, persists the reply, broadcasts it, and then checks whether this is the first exchange:

```python
elif kind == "supervisor_standalone":
    persona = self._personas.resolve(conv_id)
    system = self._prompts.render(
        persona.prompt_template,
        learning_profile="_No learning profile available yet. This will be populated after session summarization._",
    )
    reply = await self._llm.complete(system=system, messages=history)
    await self._repo.append_message(conv_id, "assistant", reply)
    await self._broadcast(
        conv_id,
        ServerChatMessage(conv_id=conv_id, sender="Supervisor", content=reply),
    )
    # Fire auto-title after the very first exchange (1 user + 1 assistant message).
    all_messages = await self._repo.list_messages(conv_id)
    if len(all_messages) == 2:
        asyncio.create_task(self._generate_auto_title(conv_id, all_messages))
```

The message count check (`len(all_messages) == 2`) is the simplest way to detect "first exchange": exactly one user message and one assistant message have been persisted at this point. After the second exchange there will be 4 messages, so the task is never fired again.

The auto-title helper fires a separate, short LLM call designed to produce a 5-word-or-fewer title, and silently eats any exception so a title failure never disrupts the session:

```python
async def _generate_auto_title(self, conv_id: str, messages: list[Message]) -> None:
    try:
        history = [{"role": m.role, "content": m.content} for m in messages]
        system = "Summarize the topic of this conversation in 5 words or fewer. Reply with only the title, no punctuation."
        title = await self._llm.complete(system=system, messages=history)
        await self._repo.set_conversation_title(conv_id, title.strip())
    except Exception:
        logger.exception("auto-title generation failed for %s", conv_id)
```

Using `asyncio.create_task` means the auto-title call runs concurrently without blocking the WebSocket response back to the client.

---

### 5. HTTP Router: `GET /conversations` and `PATCH /conversations/{conv_id}`

**Files:** [backend/src/aibil/conversations/routes.py](../../../backend/src/aibil/conversations/routes.py), [backend/src/aibil/server.py](../../../backend/src/aibil/server.py)

A new `conversations` package was created with a FastAPI router registered at `/conversations`. Both endpoints require a valid Bearer token (`require_auth` dependency).

**`GET /conversations?kind=supervisor_standalone`** — returns the authenticated user's conversations sorted by `last_message_at` descending. The user_id is taken from the auth token (never from the query string), so a user cannot list another user's conversations:

```python
@router.get("", response_model=list[ConversationMetaResponse])
async def list_conversations(
    kind: str,
    request: Request,
    current_user: User = Depends(require_auth),
) -> list[ConversationMetaResponse]:
    repo = request.app.state.conv_repo
    items = await repo.list_conversations(kind=kind, user_id=current_user.username)
    return [ConversationMetaResponse(...) for item in items]
```

**`PATCH /conversations/{conv_id}`** — updates the conversation title. Ownership is enforced in the repository: if the `user_id` on the session row doesn't match the caller, `update_conversation_title` raises `PermissionError`, which is caught and translated to a 403:

```python
@router.patch("/{conv_id}", response_model=PatchTitleResponse)
async def update_conversation_title(conv_id, body, request, current_user=Depends(require_auth)):
    repo = request.app.state.conv_repo
    try:
        updated = await repo.update_conversation_title(
            conv_id=conv_id, title=body.title, user_id=current_user.username
        )
    except PermissionError:
        raise HTTPException(status_code=403, detail="Not the owner of this conversation")
    if not updated:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return PatchTitleResponse(conv_id=conv_id, title=body.title)
```

The router is included in `create_app()` in `server.py` alongside the other routers.

---

## Frontend

### 6. Conv ID utilities

**File:** [frontend/src/lib/convId.ts](../../../frontend/src/lib/convId.ts)

Two new exported functions support creating and persisting standalone supervisor conversation IDs. Each conversation slot is indexed (0, 1, 2, …) and stored under a dedicated localStorage key:

```typescript
const SUPERVISOR_STANDALONE_KEY_PREFIX = 'aibil:supervisor_standalone';

export function getSupervisorStandaloneConvId(index: number): string {
  const storageKey = `${SUPERVISOR_STANDALONE_KEY_PREFIX}:${index}:conv_id`;
  try {
    const existing = localStorage.getItem(storageKey);
    if (existing) return existing;
  } catch {
    return `supervisor-standalone-${randomSuffix()}`;
  }
  const next = `supervisor-standalone-${randomSuffix()}`;
  try { localStorage.setItem(storageKey, next); } catch { /* unavailable */ }
  return next;
}
```

The `supervisor-standalone-` prefix ensures `kind_for_conv_id` on the backend resolves to `supervisor_standalone` rather than `supervisor`.

`freshSupervisorStandaloneConvId(index)` is also exported for cases where a brand-new conversation ID is needed at a given slot (overwriting any previously stored value).

### 7. `ConversationSidebar` component

**File:** [frontend/src/components/supervisor/ConversationSidebar.tsx](../../../frontend/src/components/supervisor/ConversationSidebar.tsx)

A purely presentational component that manages a conversation list and inline rename. Its props are:

```typescript
type Props = {
  conversations: ConversationMeta[];
  activeConvId: string | null;
  onSelect: (convId: string) => void;
  onNew: () => void;
  onRename: (convId: string, title: string) => void;
};
```

Key behaviours:

- **Fallback title:** if `conv.title` is null, the item renders `Conversation {n}` (1-indexed by array position).
- **Relative date:** a small helper converts the ISO `last_message_at` (or `created_at` if no messages yet) to a human-readable string: `"today"`, `"yesterday"`, or `"N days ago"`.
- **Inline rename:** clicking the title of the *already-active* conversation replaces the title with an `<input>` (autofocused). Clicking a *non-active* conversation calls `onSelect` instead. On blur the input calls `onRename` and reverts to a button:

```typescript
function handleTitleClick(conv: ConversationMeta) {
  if (conv.conv_id === activeConvId) {
    setEditingId(conv.conv_id);
    setEditValue(conv.title ?? '');
  } else {
    onSelect(conv.conv_id);
  }
}

function handleBlur(convId: string) {
  setEditingId(null);
  onRename(convId, editValue);
}
```

The rename input carries `aria-label="Rename conversation"` so tests and assistive technology can distinguish it from the chat textarea.

### 8. `SupervisorStandaloneView`

**File:** [frontend/src/views/SupervisorStandaloneView.tsx](../../../frontend/src/views/SupervisorStandaloneView.tsx)

The main view. It fetches the conversation list on mount, auto-selects the first conversation (or creates a new one if the list is empty), and re-joins the WebSocket whenever `activeConvId` changes:

```typescript
// Re-join when active conversation changes
const prevActiveRef = useRef<string | null>(null);
useEffect(() => {
  if (activeConvId && activeConvId !== prevActiveRef.current && status === 'connected') {
    prevActiveRef.current = activeConvId;
    history.clear();
    send({ type: 'join', conv_id: activeConvId, is_popup: false, parent_conv_id: null });
  }
}, [activeConvId, status, send, history]);
```

The `prevActiveRef` guard prevents the join from re-firing on unrelated re-renders. The `parent_conv_id: null` is significant: it signals to the backend that this is a standalone session, so the supervisor persona renders without a transcript.

History replay works through the existing WebSocket protocol: when a `join` message arrives, the backend calls `ChatService.on_join()`, which sends a `history_snapshot` back to the client. The view handles this in `handleServerMessage` — if the snapshot's `conv_id` matches the currently active conversation, `history.seedFromHistory` is called to populate the chat panel.

The "New conversation" button generates a new conv_id at the next available index, prepends it to the local conversation list, and sets it as active. The sidebar shows it immediately with a null title (which will be replaced by the auto-title after the first exchange):

```typescript
function handleNew() {
  const newId = getSupervisorStandaloneConvId(nextIndex);
  setNextIndex((n) => n + 1);
  history.clear();
  setActiveConvId(newId);
  setConversations((prev) => [
    { conv_id: newId, title: null, created_at: new Date().toISOString(), last_message_at: null },
    ...prev,
  ]);
}
```

The rename flow calls `PATCH /conversations/{conv_id}` and on success updates the local state optimistically:

```typescript
async function handleRename(convId: string, title: string) {
  const token = getToken();
  if (!token) return;
  const resp = await fetch(`${API_BASE}/conversations/${convId}`, {
    method: 'PATCH',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
  if (resp.ok) {
    setConversations((prev) =>
      prev.map((c) => (c.conv_id === convId ? { ...c, title } : c))
    );
  }
}
```

The layout is a two-panel flex container: 250px sidebar on the left, the existing `ChatPanel` filling the remainder on the right. No code or terminal panels are present — this is a chat-only interface.

### 9. Routing wiring

**Files:** [frontend/src/lib/navigate.ts](../../../frontend/src/lib/navigate.ts), [frontend/src/App.tsx](../../../frontend/src/App.tsx), [frontend/src/views/UserHomeView.tsx](../../../frontend/src/views/UserHomeView.tsx)

`'supervisor-standalone'` was added to the `AppRoute` union type. The corresponding `case` was added to `App.tsx`'s switch:

```typescript
case 'supervisor-standalone': return <SupervisorStandaloneView />;
```

The Supervisor Chat card in `UserHomeView.tsx` was changed from "coming soon" (inactive, disabled) to an active card that navigates to the new route:

```tsx
// Before
<div className="card card--inactive" aria-disabled="true">
  <h3>Supervisor Chat</h3>
  <p>Review your learning progress with an AI supervisor.</p>
  <span className="badge">Coming soon</span>
</div>

// After
<div
  className="card card--active"
  role="button"
  onClick={() => navigate('supervisor-standalone')}
>
  <h3>Supervisor Chat</h3>
  <p>Review your learning progress with an AI supervisor.</p>
</div>
```

### 10. Styles

**File:** [frontend/src/styles/supervisor-standalone.css](../../../frontend/src/styles/supervisor-standalone.css)

A new CSS file defines the two-panel view layout and all conversation sidebar styles. The sidebar uses the design system tokens (`--surface`, `--surface2`, `--border`, `--accent`, etc.) and follows the existing component patterns from the style guide. The active conversation item uses a 2px left-border accent stripe matching the sidebar navigation pattern:

```css
.conv-sidebar__item.active > .conv-sidebar__item-btn {
  background: var(--surface2);
  border-left: 2px solid var(--accent);
  color: var(--text);
}
```

The file is imported at the bottom of `index.css`.

---

## Tests

### Backend: `test_conversation_list.py`

**File:** [backend/tests/test_conversation_list.py](../../../backend/tests/test_conversation_list.py)

Covers the HTTP layer end-to-end using `TestClient` against a real in-memory SQLite database.

| Test | What it verifies |
|---|---|
| `test_list_conversations_unauthenticated` | 401 with no token |
| `test_list_conversations_empty` | 200 with empty array when user has no sessions |
| `test_list_conversations_returns_own_sessions` | Only alice's sessions are returned, not bob's |
| `test_list_conversations_includes_required_fields` | Response objects have `conv_id`, `title`, `created_at`, `last_message_at` |
| `test_list_conversations_sorted_by_last_message_desc` | Newer message → appears first in list |
| `test_patch_conversation_title_success` | 200, response body contains updated title |
| `test_patch_conversation_title_reflects_in_list` | Subsequent GET shows updated title |
| `test_patch_conversation_title_unauthenticated` | 401 with no token |
| `test_patch_conversation_title_wrong_owner` | 403 when bob tries to rename alice's conversation |
| `test_patch_conversation_not_found` | 404 for non-existent conv_id |
| `test_standalone_supervisor_does_not_include_student_transcript` | `kind_for_conv_id("supervisor-standalone-xyz")` → `"supervisor_standalone"` |
| `test_supervisor_conv_id_still_resolves_to_supervisor` | `kind_for_conv_id("supervisor-abc")` → `"supervisor"` (no regression) |

The last two tests are unit tests directly on `kind_for_conv_id` rather than HTTP tests, verifying the registry ordering (standalone checked before supervisor) without any I/O.

### Backend: `test_auto_title.py`

**File:** [backend/tests/test_auto_title.py](../../../backend/tests/test_auto_title.py)

Covers the auto-title background task in isolation, using a `FakeRepo` and `AsyncMock` for the LLM. The tests use `asyncio.sleep(0.05)` after `on_chat_message` returns to allow the `asyncio.create_task` to run.

| Test | What it verifies |
|---|---|
| `test_auto_title_generated_after_first_exchange` | After 1 user + 1 assistant message, `set_conversation_title` is called with the LLM's response; LLM called exactly twice (chat reply + title) |
| `test_auto_title_not_regenerated_on_second_exchange` | After a second exchange, LLM called 3 times total (not 4); title still holds first auto-title value |
| `test_auto_title_uses_short_summarize_prompt` | The second LLM call uses a system prompt under 300 chars containing "word", "title", or "summarize" — not the full supervisor persona prompt |

Example from the first test:

```python
llm = AsyncMock()
llm.complete.side_effect = ["Hello, how can I help?", "Learning Python"]
service = _make_service(repo, llm)

await service.on_chat_message(conv_id=conv_id, content="Hi there")
await asyncio.sleep(0.05)

assert repo._titles.get(conv_id) == "Learning Python"
assert llm.complete.call_count == 2
```

### Frontend: `ConversationSidebar.test.tsx`

**File:** [frontend/src/components/supervisor/ConversationSidebar.test.tsx](../../../frontend/src/components/supervisor/ConversationSidebar.test.tsx)

9 tests using `@testing-library/react` and `userEvent`.

| Group | Tests |
|---|---|
| Rendering | Titles shown; fallback `"Conversation N"` for null titles; "New conversation" button present; active item has `.active` class; inactive items do not |
| Interactions | `onNew` called on button click; `onSelect` called with correct `conv_id` on item click |
| Inline rename | Clicking active title renders an `<input>`; blur with new value calls `onRename(convId, newValue)` |

### Frontend: `SupervisorStandaloneView.test.tsx`

**File:** [frontend/src/views/SupervisorStandaloneView.test.tsx](../../../frontend/src/views/SupervisorStandaloneView.test.tsx)

6 tests. The view's WebSocket and `convId` dependencies are mocked; `fetch` is stubbed with `vi.stubGlobal`.

| Group | Tests |
|---|---|
| Layout | Sidebar "New conversation" button and chat input both present |
| Conversation list | Fetches and displays existing conversations on mount; clicking a non-active conversation sends a `join` for that `conv_id`; `history_snapshot` for the active `conv_id` populates chat |
| New conversation | "New conversation" button sends a `join` with a `supervisor-standalone-` prefixed `conv_id` |
| Rename | Clicking the active title, typing, and blurring calls `PATCH /conversations/{conv_id}` |

A subtlety tested here: the view auto-selects the first conversation on mount, so the first conversation is already active before any user interaction. Clicking its title once (while active) immediately enters rename mode rather than re-selecting it. The join test therefore uses a two-conversation response and clicks the *second* (non-active) conversation.

---

## Files Changed

### New files
| File | Description |
|---|---|
| `backend/src/aibil/conversations/__init__.py` | Package marker |
| `backend/src/aibil/conversations/routes.py` | `GET /conversations` and `PATCH /conversations/{conv_id}` |
| `backend/tests/test_conversation_list.py` | 12 backend HTTP + unit tests |
| `backend/tests/test_auto_title.py` | 3 auto-title unit tests |
| `docs/prompts/supervisor_standalone_persona.md` | Standalone supervisor system prompt |
| `frontend/src/components/supervisor/ConversationSidebar.tsx` | Sidebar component |
| `frontend/src/components/supervisor/ConversationSidebar.test.tsx` | 9 sidebar tests |
| `frontend/src/views/SupervisorStandaloneView.tsx` | Main standalone view |
| `frontend/src/views/SupervisorStandaloneView.test.tsx` | 6 view tests |
| `frontend/src/styles/supervisor-standalone.css` | Sidebar and view styles |

### Modified files
| File | Change |
|---|---|
| `backend/src/aibil/storage/schema.sql` | Added `conversation_title TEXT` to sessions table |
| `backend/src/aibil/storage/base.py` | Added `ConversationMeta`; extended `ConversationRepository` protocol |
| `backend/src/aibil/storage/sqlite.py` | Added migration + 3 new methods |
| `backend/src/aibil/personas/supervisor.py` | Added `build_supervisor_standalone_persona()` |
| `backend/src/aibil/personas/registry.py` | Added `supervisor-standalone` prefix check and registry entry |
| `backend/src/aibil/orchestration/chat_service.py` | Added `supervisor_standalone` branch + `_generate_auto_title` helper |
| `backend/src/aibil/server.py` | Included `conversations_router` |
| `frontend/src/lib/convId.ts` | Added `getSupervisorStandaloneConvId` and `freshSupervisorStandaloneConvId` |
| `frontend/src/lib/navigate.ts` | Added `'supervisor-standalone'` to `AppRoute` |
| `frontend/src/App.tsx` | Added `supervisor-standalone` case |
| `frontend/src/views/UserHomeView.tsx` | Activated Supervisor Chat card |
| `frontend/src/styles/index.css` | Imported `supervisor-standalone.css` |

---

## Test Counts

| Suite | Before | After |
|---|---|---|
| Backend (`uv run pytest`) | 200 | **215** |
| Frontend (`npm test`) | 285 | **303** |
