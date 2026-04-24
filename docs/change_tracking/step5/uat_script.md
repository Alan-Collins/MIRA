# Step 5 — Supervisor Standalone Chat: User Acceptance Testing Script

## Prerequisites

Before starting, have the application running:

```bash
# Terminal 1 — backend
cd backend
cp .env.example .env          # set ANTHROPIC_API_KEY if not already set
uv run uvicorn aibil.server:app --host localhost --port 8765 --reload

# Terminal 2 — frontend
cd frontend
npm run dev                   # http://localhost:5173
```

You will need one account:
- A **user** account (to experience the Supervisor Chat scenario)

If no account exists, create one via an existing manager account or the `/register` endpoint.

**Important:** Before starting sections 1–5, clear `localStorage` in your browser for `localhost:5173` to ensure clean state (DevTools → Application → Storage → Clear site data). This prevents stale conv_id slots from interfering with new-conversation tests.

---

## Section 1 — User Home: Supervisor Chat Card

**Goal:** Verify that the Supervisor Chat card on the user home page is always active and navigates to the standalone view.

### 1.1 — Supervisor Chat card is always active

1. Log in as a user.
2. Navigate to User Home.
3. Locate the "Supervisor Chat" card in the card grid.

**Pass:** The card has the active visual style (not dimmed, no "Not currently active." or "Coming soon" badge). It does **not** depend on any exercise being activated by a manager.

**Fail:** The card is dimmed, disabled, or shows a "Coming soon" or inactive badge.

---

### 1.2 — Supervisor Chat card navigates to the standalone view

1. From User Home, click the "Supervisor Chat" card.

**Pass:** The view changes to the Supervisor Chat interface. A left sidebar ("New conversation" button + conversation list) and a right chat panel are visible. No code panel or terminal panel is shown.

**Fail:** Clicking the card does nothing, navigates to the wrong page, or the page crashes.

---

## Section 2 — Supervisor Standalone View: Layout

**Goal:** Verify the two-panel layout of the standalone view.

### 2.1 — Left sidebar is visible with "New conversation" button

1. Navigate to Supervisor Chat.

**Pass:** A sidebar is visible on the left (roughly 250px wide). It contains a "New conversation" button at the top.

**Fail:** No sidebar, or "New conversation" button is missing.

---

### 2.2 — Right panel shows chat only (no code or terminal)

1. Navigate to Supervisor Chat.

**Pass:** The right panel contains only a chat input area and a message list. There is no code editor, no "Run" button, and no terminal panel.

**Fail:** Code editor, Run button, or terminal panel is present.

---

### 2.3 — View title is "AIBiL Supervisor" in the top bar

1. Navigate to Supervisor Chat.

**Pass:** The top bar reads "AIBiL Supervisor" (or similar). A "Home" button is present in the top bar.

**Fail:** The top bar shows a different title, or the Home button is missing.

---

### 2.4 — Home button returns to User Home

1. From Supervisor Chat, click the "Home" button in the top bar.

**Pass:** The view returns to User Home.

**Fail:** Clicking Home does nothing or navigates to the wrong page.

---

## Section 3 — First Conversation Auto-Start

**Goal:** Verify that the view auto-starts a conversation when no prior conversations exist.

*Clear localStorage before this section if you have not already done so.*

### 3.1 — A new conversation is created automatically when no history exists

1. Clear localStorage for `localhost:5173` (DevTools → Application → Storage → Clear site data).
2. Navigate to Supervisor Chat.

**Pass:** The chat panel is immediately active (chat input is enabled). The sidebar shows one item with a fallback title ("Conversation 1"). No manual action was needed to start chatting.

**Fail:** The chat panel is disabled or shows an error, or the sidebar is empty with no conversation listed.

---

## Section 4 — Sending Messages and Receiving Replies

**Goal:** Verify that the user can converse with the AI supervisor and that the supervisor persona behaves correctly.

### 4.1 — Sending a message receives an AI reply

1. Navigate to Supervisor Chat.
2. Type a message in the chat input: `Hello, I'd like to review my progress with Python.`
3. Press Enter (or click Send).

**Pass:**
- Your message appears in the chat panel attributed to you.
- Within a few seconds an AI reply appears attributed to "Supervisor".
- The reply is conversational and relevant (asks a question or invites further reflection). It does **not** include a raw JSON payload or `[CODE CHANGE]` markers.

**Fail:** No reply appears, the reply is attributed incorrectly, or the reply contains raw JSON.

---

### 4.2 — Supervisor does not include a student transcript section

1. Send a message: `What topics have I been struggling with?`

**Pass:** The AI responds with a general message acknowledging that no learning profile is available yet, OR it responds with general guidance. The AI does **not** reference a student session transcript or quote previous TA Office Hours conversations as if it can see them.

**Fail:** The AI quotes content from a TA Office Hours session (from a different conv_id) as if it has access to it.

---

## Section 5 — Auto-Title Generation

**Goal:** Verify that a conversation is automatically titled after the first exchange.

### 5.1 — Title is generated after the first reply

1. Start a new conversation (clear localStorage or use "New conversation") with no prior messages.
2. Send the message: `I want to understand recursion better.`
3. Wait for the AI to reply.
4. Wait approximately 5–10 seconds for the auto-title background task to complete.
5. Navigate away from Supervisor Chat (click Home) and then return to Supervisor Chat.

**Pass:** The conversation in the sidebar now shows a short auto-generated title (e.g., "Understanding Recursion Better" or similar, 5 words or fewer). It no longer shows the fallback "Conversation 1".

**Fail:** The sidebar still shows "Conversation 1" (or the fallback) after the first exchange and a page reload.

---

### 5.2 — Title is not regenerated after the second exchange

1. With the auto-titled conversation from 5.1 active, note the current title.
2. Send a second message: `Can you give me an example?`
3. Wait for the AI reply.
4. Wait 5–10 seconds.
5. Navigate away and return to Supervisor Chat.

**Pass:** The conversation title is unchanged from the one generated in 5.1. A second auto-title was not generated.

**Fail:** The conversation title changes after the second message.

---

## Section 6 — Conversation History Persistence

**Goal:** Verify that conversation history is replayed when the user returns to an existing conversation.

### 6.1 — History is replayed on page reload

1. Have a conversation with at least 2 user messages and 2 AI replies.
2. Reload the page (F5 / Cmd+R).

**Pass:** After reload, the chat history is restored. Both user messages and "Supervisor" replies are visible in the chat panel.

**Fail:** The chat panel is empty after reload.

---

### 6.2 — History is replayed when switching back to a conversation

1. Start a conversation and send 2 messages.
2. Click "New conversation" to start a fresh conversation.
3. Click the first conversation in the sidebar to switch back to it.

**Pass:** The chat panel shows the previous messages from the first conversation.

**Fail:** The chat panel is empty or shows the second conversation's messages when the first is selected.

---

## Section 7 — Multiple Conversations

**Goal:** Verify the "New conversation" button creates a distinct conversation and that switching works correctly.

### 7.1 — New conversation button creates a separate conversation

1. Navigate to Supervisor Chat (with at least one existing conversation already listed).
2. Note the conv_id of the active conversation (visible in the browser Network tab or DevTools WebSocket frames).
3. Click "New conversation".

**Pass:**
- The chat panel clears.
- The sidebar gains a new item at the top (with a fallback title like "Conversation 2").
- The new item is highlighted as active.
- The original conversation is still listed below it.
- The new conv_id (visible in the join WebSocket frame) is **different** from all existing conversation IDs.

**Fail:** The chat panel does not clear, no new item appears in the sidebar, the original conversation disappears, or the new conv_id is the same as an existing conversation.

---

### 7.2 — Switching between conversations loads the correct history

1. With two conversations in the sidebar (from 7.1):
   - Conversation 1 has at least one message ("Topic: sorting algorithms.").
   - Conversation 2 is empty (no messages sent yet).
2. Click Conversation 1 in the sidebar.

**Pass:** The chat panel shows the message from Conversation 1.

**Fail:** The chat panel is empty, or it shows messages from Conversation 2.

---

### 7.3 — Conversations are listed most-recently-active first

1. Have two or more conversations.
2. Switch to the older conversation and send a new message.

**Pass:** The older conversation moves to the top of the sidebar list after the new message (or after a page reload).

**Fail:** The order does not update or is not sorted by most recent activity.

---

## Section 8 — Inline Conversation Rename

**Goal:** Verify that the user can rename a conversation by clicking its title in the sidebar.

### 8.1 — Clicking the active conversation title opens the rename input

1. Navigate to Supervisor Chat with at least one conversation visible in the sidebar.
2. Click on the title text of the currently active conversation.

**Pass:** The title is replaced by an inline text input (`<input>`) containing the current title (or blank if no title). The input is focused automatically.

**Fail:** Nothing happens, or the view navigates away.

---

### 8.2 — Blurring the rename input saves the new title

1. With the rename input open (from 8.1), clear the field and type: `My Custom Title`
2. Click anywhere outside the input (blur).

**Pass:**
- The input is replaced by the new title "My Custom Title".
- After a page reload, the conversation still shows "My Custom Title".

**Fail:** The title reverts to the previous value, or the rename is not persisted after reload.

---

### 8.4 — Blurring with an empty rename input reverts to the original title

1. Click the active conversation title to open the rename input.
2. Select all text in the input and delete it (leave the field empty).
3. Click anywhere outside the input (blur) without typing anything.

**Pass:**
- The rename input closes.
- The original title (or fallback "Conversation N") is shown — the title is **not** blank.
- No PATCH request is sent to the server (verify in the Network tab).

**Fail:** The title is saved as blank, a PATCH is sent with an empty title, or the title disappears from the sidebar.

---

### 8.3 — Clicking a non-active conversation selects it (does not open rename)

1. With two conversations in the sidebar, make sure Conversation A is active.
2. Click the title of Conversation B (the non-active one).

**Pass:** Conversation B becomes active (highlighted) and the chat panel loads Conversation B's history. No rename input appears.

**Fail:** A rename input appears for Conversation B, or the conversation is not switched.

---

## Section 9 — Conversation List API: Access Control

**Goal:** Verify that the API enforces authentication and ownership.

*Run these checks using curl or a REST client.*

### 9.1 — Unauthenticated GET returns 401

```bash
curl -s -o /dev/null -w "%{http_code}" \
  "http://localhost:8765/conversations?kind=supervisor_standalone"
```

**Pass:** Response code is `401`.

**Fail:** Any other response code.

---

### 9.2 — Unauthenticated PATCH returns 401

```bash
curl -s -o /dev/null -w "%{http_code}" -X PATCH \
  -H "Content-Type: application/json" \
  -d '{"title":"x"}' \
  "http://localhost:8765/conversations/supervisor-standalone-nonexistent"
```

**Pass:** Response code is `401`.

**Fail:** Any other response code.

---

### 9.3 — PATCH on nonexistent conversation returns 404

```bash
# First, obtain a valid token by logging in via the UI and inspecting the Authorization header,
# or by using the /login endpoint:
TOKEN=$(curl -s -X POST http://localhost:8765/login \
  -H "Content-Type: application/json" \
  -d '{"username":"<your_user>","password":"<your_password>"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

curl -s -o /dev/null -w "%{http_code}" -X PATCH \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"x"}' \
  "http://localhost:8765/conversations/supervisor-standalone-doesnotexist"
```

**Pass:** Response code is `404`.

**Fail:** Any other response code.

---

## Section 10 — conv_id Prefix Routing

**Goal:** Verify that the `supervisor-standalone-*` conv_id prefix routes to the standalone persona (not the popup supervisor persona).

### 10.1 — Standalone conv_id resolves to supervisor_standalone kind

*This is verified by the backend unit tests (test_conversation_list.py), but also confirm manually:*

1. In the Supervisor Chat view, open the browser DevTools → Network tab.
2. Find the WebSocket connection to `/ws`.
3. Send a message and observe the WebSocket frames.
4. Confirm the `join` message sent by the client contains a `conv_id` starting with `supervisor-standalone-`.

**Pass:** The `join` frame's `conv_id` starts with `supervisor-standalone-`.

**Fail:** The `conv_id` starts with `supervisor-` (without "standalone") or any other prefix.

---

## Section 11 — Regression: Popup Supervisor Still Works

**Goal:** Verify that the existing popup supervisor (mid-session from TA Office Hours) is not broken by the step 5 changes.

### 11.1 — TA Office Hours popup supervisor is unaffected

1. As manager, ensure a TA Office Hours exercise is active.
2. As user, navigate to TA Office Hours and start a conversation.
3. Open the Supervisor popup (the "Supervisor" button in the TA Office Hours view).
4. Send a message in the popup.

**Pass:** The popup supervisor responds normally. It uses the student session transcript in its context (references the TA session if applicable). The popup works as it did before step 5.

**Fail:** The popup is broken, the supervisor does not respond, or the popup uses the standalone persona (no transcript awareness).

---

## Section 12 — Regression Check: Test Suites

### 12.1 — Backend test suite

```bash
cd backend && uv run pytest
```

**Pass:** All tests pass (expected: 215).

**Fail:** Any test failure.

---

### 12.2 — Frontend test suite

```bash
cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test
```

**Pass:** All tests pass (expected: 303).

**Fail:** Any test failure.

---

## Section A — Sidebar Fallback Title

**Goal:** Verify the fallback title format when a conversation has no auto-generated or user-set title.

### A.1 — Conversation with no title shows "Conversation N" fallback

1. Clear localStorage and navigate to Supervisor Chat. Do not send any messages.

**Pass:** The sidebar shows a single item with the title "Conversation 1" (not blank).

**Fail:** The sidebar item shows a blank title or no title.

---

### A.2 — Second conversation shows "Conversation 2" fallback

1. Click "New conversation" without sending any messages to Conversation 1.

**Pass:** The new item shows "Conversation 2" in the sidebar.

**Fail:** The item shows "Conversation 1" or a blank title.

---

## Section B — Relative Date in Sidebar

**Goal:** Verify the relative date shown next to each conversation title.

### B.1 — New conversation created today shows "today"

1. Create a new conversation and send a message.

**Pass:** The relative date below the conversation title reads "today".

**Fail:** The date is blank, shows a raw ISO timestamp, or shows "yesterday" or "N days ago".

---

## Section C — Connection Disconnect Banner

**Goal:** Verify the user is notified if the WebSocket connection is lost.

### C.1 — Disconnect shows system message

1. Navigate to Supervisor Chat.
2. Stop the backend server (Ctrl+C in the backend terminal).
3. Wait a few seconds.

**Pass:** A system message appears in the chat panel reading something like "Connection lost – retrying in 3 s…".

**Fail:** No message appears, or the page crashes silently.

---

## Summary Checklist

| # | Area | Pass | Fail | Explanation/Details |
|---|---|---|---|---|
| 1.1 | Supervisor Chat card always active on User Home | ✅ | | Card renders as active button; no "Coming soon" or inactive badge. TA/Pair Coding correctly show "Not currently active." |
| 1.2 | Card navigates to Supervisor Standalone view | ✅ | | Clicking card renders two-panel layout with sidebar and chat-only panel. |
| 2.1 | Left sidebar with "New conversation" button | ✅ | | Sidebar present; "New conversation" button at top. |
| 2.2 | Right panel is chat-only (no code/terminal) | ✅ | | No code editor, no Run button, no terminal visible. |
| 2.3 | TopBar shows "AIBiL Supervisor" and Home button | ✅ | | Top bar reads "AIBiL Supervisor" with a "Home" button. |
| 2.4 | Home button returns to User Home | ✅ | | Clicking Home navigates back to the card grid. |
| 3.1 | Auto-starts new conversation when no history exists | | ❌ | Chat input is enabled and a conv_id is assigned, but the sidebar is empty — the auto-started conversation is never added to `conversations` state. Root cause: initial GET to `/conversations` fails via Vite proxy (missing `/conversations` proxy rule in vite.config.ts); the catch block runs and leaves `conversations = []`. The new conv_id is set as active but not appended to the list. |
| 4.1 | Sending a message receives an AI reply | ✅ | | User message appears attributed to "You"; AI reply appears attributed to "Supervisor". Reply is conversational with no raw JSON. |
| 4.2 | Supervisor does not reference TA session transcript | ✅ | | Supervisor acknowledged no learning profile exists and responded with general questions. No cross-session data leakage observed. |
| 5.1 | Auto-title generated after first exchange | | ❌ | Backend API confirms `_generate_auto_title` ran and called `set_conversation_title`, but stored title is `""` (empty string) — LLM returned empty for both tested conversations. Additionally, even a valid title would not be visible in the sidebar due to the proxy bug (3.1). |
| 5.2 | Auto-title not regenerated after second exchange | NA | | Cannot evaluate: 5.1 failed (no title generated), so no baseline title exists to compare. Backend shows title unchanged at `""` after second exchange, which is consistent with not regenerating, but is inconclusive. |
| 6.1 | Chat history replayed on page reload | ✅ | | After full page reload and navigation back to Supervisor Chat, both user messages and Supervisor replies were restored from the backend. |
| 6.2 | History replayed when switching back to conversation | ✅ | | Clicking a non-active sidebar conversation loaded the correct prior messages (sorting algorithms conversation visible on switch). |
| 7.1 | New conversation button creates separate conversation | | ❌ | Clicking "New conversation" creates a new conv_id and clears the chat panel, but the original conversation does not appear in the sidebar alongside the new one. `handleNew()` prepends only the new entry; the original was never in `conversations` state (same proxy bug as 3.1). |
| 7.2 | Switching conversations loads correct history | ✅ | | With two conversations in state (created via handleNew), switching to the non-active one loaded the correct message history. |
| 7.3 | Conversations listed most-recently-active first | | ❌ | After sending a new message in the second conversation, the sidebar order did not change. There is no client-side reordering logic; the only reordering would occur on page reload via the sorted API response, which fails due to the proxy bug. |
| 8.1 | Clicking active title opens rename input | ✅ | | Clicking the active conversation title replaced it with a focused `<input>` containing the current title value. |
| 8.2 | Blur saves new title and persists after reload | | ❌ | PATCH request is sent correctly with `{"title":"My Custom Title"}`, but the Vite dev proxy returns 404 (missing `/conversations` proxy rule). Direct PATCH to port 8765 succeeds. Title reverts to fallback in the UI. |
| 8.3 | Clicking non-active conversation selects it (no rename) | ✅ | | Clicking non-active "Conversation 2" made it active and loaded its history. No rename input appeared. |
| 8.4 | Blur with empty input reverts title (no blank save) | ✅ | | Blurring with an empty rename input closed the input, showed the fallback title, and sent no PATCH request. |
| 9.1 | Unauthenticated GET returns 401 | ✅ | | `curl` to `/conversations?kind=supervisor_standalone` without auth returns 401. |
| 9.2 | Unauthenticated PATCH returns 401 | ✅ | | `curl` PATCH without auth returns 401. |
| 9.3 | PATCH on nonexistent conversation returns 404 | ✅ | | Authenticated PATCH to non-existent conv_id returns 404. |
| 10.1 | WebSocket join uses supervisor-standalone- prefix | ✅ | | UI shows `conv: supervisor-standalone-<id>` for all standalone conversations. |
| 11.1 | TA Office Hours popup supervisor unaffected | ✅ | | Popup supervisor responded and referenced the student's TA session transcript (mentioned the student's Python list question). Popup uses `supervisor-` prefix (not `supervisor-standalone-`). Unaffected by Step 5 changes. |
| 12.1 | Backend test suite: 215 passed | ✅ | | All 215 tests passed. |
| 12.2 | Frontend test suite: 303 passed | ✅ | | 306 tests passed (3 new tests added since script was written). |
| A.1 | Fallback title "Conversation 1" shown when no title | | ❌ | Sidebar is empty after initial load (same proxy bug as 3.1). "Conversation 1" fallback only appears after `handleNew()` is called, not for the auto-started conversation. |
| A.2 | Second conversation shows "Conversation 2" | | ❌ | After clicking "New conversation", the new entry is prepended to the list and shows as "Conversation 1" (index 0). The old conversation (if visible) becomes "Conversation 2". The new item never shows "Conversation 2". |
| B.1 | New conversation shows "today" as relative date | ✅ | | After clicking "New conversation", the sidebar entry showed "today" as the relative date. |
| C.1 | Disconnect banner shown in chat panel | ✅ | | "Connection lost – retrying in 3 s…" system message appears on disconnect. Secondary bug: the message is appended on every retry cycle rather than shown once, resulting in hundreds of duplicate messages accumulating. |

---

## UAT Result Summary

**Tested:** 2026-04-24 | **Tester:** Claude Code (automated) | **Branch:** claude/changes-20260424-070211

**Counts:** 23 Pass / 7 Fail / 1 NA (out of 31 test cases)

**Overall verdict:** Core chat functionality and access control pass; 7 failures are caused by two bugs — the most critical blocks the sidebar, auto-title visibility, and rename persistence.

**Bugs to file:**

1. **[Critical] Missing `/conversations` proxy rule in `frontend/vite.config.ts`** — The Vite dev server does not proxy `/conversations/*` to the backend. All GET requests receive the SPA HTML (JSON parse fails, catch block runs, `conversations` state stays empty). All PATCH requests receive Vite's 404. This single bug causes failures in tests 3.1, 7.1, 8.2, A.1, and contributes to 7.3. Fix: add `'/conversations': BACKEND` to the proxy config.

2. **[High] Auto-title `_generate_auto_title` stores empty string** — The LLM call in `backend/src/aibil/orchestration/chat_service.py:_generate_auto_title` runs without exception but `title.strip()` is `""` for both tested conversations. The stored title is `""` rather than a meaningful phrase. Affects tests 5.1 and 5.2.

3. **[Low] Disconnect banner duplicates on every retry** — `SupervisorStandaloneView` appends a "Connection lost" system message on each `disconnected` status transition, but the WebSocket retries every 3 s, so the message accumulates indefinitely. Should show at most one banner (or replace the previous one). Affects C.1 secondary behavior.
