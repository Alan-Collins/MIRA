## Step 5 — Build the Supervisor Chat with Conversation History

> This is step 5 of 7 in @docs/Roadmap.md. Steps 1–4 are already complete.

### Task
Build the standalone Supervisor Chat with persistent conversation history.

### Goal
The supervisor AI is currently only reachable as a popup mid-session. This step promotes it to a first-class standalone interface where students can have extended conversations, revisit past discussions, and get personalized guidance that draws on their full learning history. The conversation list sidebar mirrors how Claude.ai surfaces prior chats — conversations are listed chronologically, auto-titled after the first exchange, and can be renamed or continued at any time.

### Background
The supervisor persona exists in `backend/src/aibil/personas/supervisor.py`. Supervisor sessions use conv_id prefix `"supervisor-"` and carry a `parent_conv_id` FK to a main session. The popup view is `frontend/src/views/SupervisorView.tsx`. Conversation history is replayed to the client via `HistorySnapshot` in `ChatService.on_join()`. Auth is in place from Step 2.

### Structuring your work
Before starting, create a file called TASKS.md. As you complete each task, 
check it off. Before proceeding to the next step, update TASKS.md with your 
exact point and what the very next step is.

### What to build

#### Backend

1. **Named conversations**: Add a `conversation_title` column (nullable TEXT) to the `sessions` table in `backend/src/aibil/storage/schema.sql`.

2. **Conversation list endpoints** (new HTTP router `backend/src/aibil/conversations/routes.py`):
   - `GET /conversations?kind=supervisor_standalone&user_id={user_id}` — returns `[{conv_id, title, created_at, last_message_at}]` sorted by `last_message_at` descending. Compute `last_message_at` by querying the latest message timestamp per conv_id.
   - `PATCH /conversations/{conv_id}` — update `conversation_title` (authenticated, owner only).

3. **Standalone supervisor persona**: In `backend/src/aibil/personas/supervisor.py`, add standalone mode detection: when `parent_conv_id` is null, omit the transcript section from the system prompt and only include the user's learning profile summary (placeholder text is fine here since summarization is Step 7).

4. **Conv_id prefix**: Add `"supervisor-standalone-*"` → standalone supervisor persona in `backend/src/aibil/personas/registry.py`. Add `getSupervisorStandaloneConvId(index: number)` in `frontend/src/lib/convId.ts` using `localStorage["aibil:supervisor_standalone:{index}:conv_id"]`.

5. **Auto-title generation**: After the first assistant reply in a standalone supervisor session, fire a background task (`asyncio.create_task`) that calls Claude with a short "summarize this conversation in 5 words or fewer" prompt and stores the result as `conversation_title`. Add this to `ChatService.on_chat_message()` when `session.kind == "supervisor_standalone"` and it is the first exchange.

#### Frontend

6. **Supervisor standalone view** (`frontend/src/views/SupervisorStandaloneView.tsx`):
   - Two-panel layout:
     - **Left sidebar** (250px): conversation list with title + relative date, "New conversation" button at top
     - **Right panel**: chat window using the existing `ChatPanel` component
   - On mount: fetch conversation list. If no conversations exist, auto-start a new one.
   - "New conversation": generate a new conv_id (increment index), connect WebSocket, send join.
   - Click existing conversation: switch active conv_id, reconnect WebSocket, send join (triggers `HistorySnapshot` replay).
   - Title editing: clicking a title in the sidebar turns it into an inline `<input>`; on blur, call `PATCH /conversations/{conv_id}`.
   - No code or terminal panels — chat only.

7. **User home**: In `frontend/src/views/UserHomeView.tsx`, the "Supervisor Chat" card is always active. Navigating to it opens `SupervisorStandaloneView`.

8. **Sidebar component** (`frontend/src/components/supervisor/ConversationSidebar.tsx`):
   - Props: `conversations: ConversationMeta[]`, `activeConvId: string | null`, `onSelect(convId)`, `onNew()`, `onRename(convId, title)`
   - Renders list items with title (fallback: "Conversation {n}") and relative date (e.g. "2 days ago").
   - Inline rename: click title → `<input>` → blur → `onRename`.

### Existing files to read first
- `docs/style-guide.md` — styles to use on new pages
- `backend/src/aibil/personas/supervisor.py` — current supervisor persona builder to extend
- `backend/src/aibil/orchestration/chat_service.py` — `on_join()` for history replay; `on_chat_message()` for where to add auto-title generation
- `backend/src/aibil/storage/sqlite.py` — query patterns; `ensure_session()` to understand session creation
- `backend/src/aibil/storage/base.py` — `Session` dataclass and `ConversationRepository` protocol to extend
- `frontend/src/views/SupervisorView.tsx` — existing supervisor popup to understand the patterns
- `frontend/src/lib/convId.ts` — conv ID generation to extend
- `frontend/src/hooks/useChatHistory.ts` — chat history state to reuse

### Testing
- Follow TDD: write tests first, confirm red, implement, confirm green.
- Backend: `backend/tests/test_conversation_list.py` — list endpoint returns correct conversations for user; PATCH updates title; standalone mode omits transcript.
- Backend: `backend/tests/test_auto_title.py` — auto-title is generated after first exchange (mock the LLM call); not generated on subsequent exchanges.
- Frontend: `frontend/src/views/SupervisorStandaloneView.test.tsx` — renders sidebar, new conversation creates new conv_id, clicking a conversation loads its history, rename triggers PATCH.
- Frontend: `frontend/src/components/supervisor/ConversationSidebar.test.tsx` — renders list, active item highlighted, inline rename.
- Run full suites: `cd backend && uv run pytest` and `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`
