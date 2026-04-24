on manager reporting and statistics page, the error message "Unexpected token '<', "<!doctype "... is not valid JSON" shows

in exercise configuration screen, while editing an exercise, allow students to reset their session message is not aligned with checkbox

when impersonating a student or when logged in as a student role user, in an AI office hours exercise or in pair coding exercise, after sending a message, no message appears in the chat window.

---

## Reproduction Report: "No message appears after Send" (AI Office Hours)

**Date:** 2026-04-24  
**Reproduced by:** Playwright automated session  
**User account:** `user` / `changeme` (student role, `sub: 2`)

### Reproduction Steps

1. Navigate to `http://localhost:5173/`
2. Log in as `user` / `changeme`
3. Click **TA Office Hours**
4. Wait for top-right status indicator to show **connected**
5. Type a message: `Hello, I have a question about Python`
6. Click **Send**

**Result:** Message disappears, status flips to **disconnected**, banner "Connection lost – retrying in 3 s…" appears. Chat is empty after reconnect.  
**Expected:** User message appears in chat, AI persona responds.

### UI State Change

| Before Send | After Send |
|---|---|
| Status: `connected` | Status: `disconnected` |
| Send button enabled | Send button disabled |
| Text in input | Input cleared, message gone |
| Empty chat | "Connection lost – retrying in 3 s…" banner |

**URL:** `http://localhost:5173/`  
**Conversation ID (chat header):** `conv: main-f46ktwv`

### DOM Elements

- **Chat textarea:** `<textarea placeholder="Type a message… (Enter to send, Shift+Enter for newline)">` — accessibility ref `e70`
- **Send button:** `<button>Send</button>` — ref `e71`; becomes `[disabled]` after click
- **Status indicator:** ref `e42` — changes from `connected` → `disconnected`
- **Reconnect banner:** ref `e75` — `<div>Connection lost – retrying in 3 s…</div>` appears in chat panel

### Browser Console

```
[WARNING] WebSocket connection to
  'ws://localhost:8765/ws?token=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...'
  failed: WebSocket is closed before the connection is established.
  @ http://localhost:5173/src/hooks/useWebSocket.ts:48
```

### HTTP Network Requests (no failures)

```
POST /auth/login                             200 OK
GET  /exercises/active?kind=ta_office_hours  200 OK  (×4, each reconnect)
GET  /exercises/active?kind=pair_coding      200 OK  (×2)
```

No HTTP-layer errors. All traffic to the backend uses WebSocket (`ws://`), not HTTP.

### Backend Traceback (from `/tmp/backend.log`)

```
2026-04-24 15:25:45,147 ERROR aibil.ws.routes: unhandled error on /ws
Traceback (most recent call last):
  File ".../aibil/ws/routes.py", line 29, in websocket_endpoint
    conv_id = await handler.dispatch(ws, raw, user_id=user.username)
  File ".../aibil/ws/handler.py", line 48, in dispatch
    await self._chat.on_chat_message(conv_id=msg.conv_id, content=msg.content)
  File ".../aibil/orchestration/chat_service.py", line 157, in on_chat_message
    raw = await self._llm.complete(
  File ".../aibil/llm/anthropic_client.py", line 38, in complete
    response = await self._client.messages.create(
  File ".../anthropic/_base_client.py", line 521, in _build_request
    headers = self._build_headers(...)
  File ".../anthropic/_client.py", line 436, in _validate_headers
    raise TypeError(
TypeError: "Could not resolve authentication method. Expected either api_key or
auth_token to be set. Or for one of the `X-Api-Key` or `Authorization` headers
to be explicitly omitted"
```

### Root Cause: Two Layered Problems

**Problem 1 — Missing `ANTHROPIC_API_KEY` (immediate trigger in this environment)**

`backend/.env` has `ANTHROPIC_API_KEY=` (empty). The Anthropic SDK raises a `TypeError` during request construction, before any network call is attempted.

**Problem 2 — Unhandled exception crashes the WebSocket (architectural bug)**

The `TypeError` propagates unhandled all the way up to `routes.py:29`. There is no `try/except` around the `dispatch` call, so FastAPI closes the WebSocket instead of sending an error frame. The user's message is also lost — it is not persisted before the LLM call fails.

Call chain:
```
backend/src/aibil/ws/routes.py:29          websocket_endpoint  ← no error handling here
  backend/src/aibil/ws/handler.py:48       dispatch
    backend/src/aibil/orchestration/chat_service.py:157  on_chat_message
      backend/src/aibil/llm/anthropic_client.py:38       complete  ← TypeError raised here
```

### Pair Coding

The Pair Coding card is rendered as a non-interactive `<div>` with text "Not currently active." — it cannot be clicked and could not be tested. The same architectural problems above apply if it is enabled.
