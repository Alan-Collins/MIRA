# Bug Report: Chat Messages Invisible After Sending

**Date:** 2026-04-24  
**URL:** http://localhost:5173/  
**Reproduced as:** student (username: `user`)

---

## Steps to Reproduce

1. Navigate to http://localhost:5173/
2. Log in with credentials: username `user`, password `changeme`
3. Click **TA Office Hours** on the dashboard
4. Type any message in the chat input (e.g. "Hello, I have a question about Python.")
5. Click **Send** (or press Enter)

## Observed Behaviour

The chat panel remains visually blank. No sent message appears, and no AI response appears. The input clears and the Send button disables (indicating the message was submitted), but the chat area stays empty.

## Expected Behaviour

The sent message should appear in the chat panel immediately under a "You" label, followed by the AI persona's reply under a "Student" label.

---

## Technical Analysis

### Messages ARE in the DOM

JavaScript DOM inspection confirmed that messages are correctly added to the DOM and have valid layout geometry:

```
.chat-messages  (display: flex, height: 936px, overflow: auto)
  └── .msg-row.user   x=966  y=143  w=286  h=68.9px   ← "You" message
  └── .msg-row.peer   x=675  y=221  w=449  h=131.7px  ← "Student" reply
```

Both elements are within the viewport and have correct text content. The issue is not missing data or a failed network request.

### Root Cause: `send` is not memoized, causing an infinite join/remount loop

After adding `animation-fill-mode: forwards` to `chat.css` line 36, the computed style confirmed the fix was applied (`animationFillMode: "forwards"`), yet the chat messages are **still invisible**. A second live inspection taken well after the 0.2s animation window showed:

```
opacity:            0                              ← still invisible
animationPlayState: "running"                      ← animation just restarted
transform:          matrix(1, 0, 0, 1, 0, 6)      ← stuck at the "from" keyframe
```

This means the animation is being **restarted continuously** — the DOM element is being unmounted and remounted faster than the 0.2s animation can complete, so it perpetually shows the start frame (`opacity: 0`).

**Why elements keep remounting — the render loop:**

`send` in [`useWebSocket.ts`](frontend/src/hooks/useWebSocket.ts) is a plain function (not `useCallback`), so it gets a new reference on every render of `MainView`:

```ts
// useWebSocket.ts — not memoized, new reference on every render
function send(msg: ClientMessage) { ... }
```

`MainView` lists `send` as a dependency of the join effect:

```ts
// MainView.tsx:108
useEffect(() => {
  if (!convId) return;
  return onOpen(() => send({ type: 'join', ... }));
}, [onOpen, convId, send]);   // ← send is new on every render
```

`onOpen` immediately fires the handler when the WebSocket is already open:

```ts
// useWebSocket.ts:77
if (wsRef.current?.readyState === WebSocket.OPEN) {
  try { handler(); } catch { /* ... */ }
}
```

This creates a cycle:
1. Any state change re-renders `MainView` → `send` gets a new reference
2. Effect cleanup + re-run → `onOpen` fires immediately (WS is open) → `join` sent to backend
3. Backend responds with `history_snapshot`
4. `seedFromHistory` is called → **generates new IDs for all messages** (`nextId()` increments a module-level counter)
5. `setEntries(newEntries)` → React sees new keys → **unmounts all `.msg-row` elements, mounts fresh ones**
6. Each fresh element starts `fadeUp` from `opacity: 0` → re-render → go to step 1

The `.msg-row` elements are remounted on every cycle. With `animation-fill-mode: forwards`, the animation would eventually reach `opacity: 1` — but only if the element lives longer than 0.2s. Because the cycle repeats faster than that, messages are always at the start frame.

**`seedFromHistory` assigns fresh IDs on every call** ([`useChatHistory.ts`](frontend/src/hooks/useChatHistory.ts) lines 46–53), which is the mechanism that forces React to remount rather than update the existing elements:

```ts
const seedFromHistory = useCallback((messages: HistoryMessage[]) => {
  const mapped = messages.map((m) => ({ ...m, id: nextId() }));  // ← new ID every time
  setEntries(mapped);
}, [opts.peerLabel]);
```

### Earlier (now superseded) finding: CSS `animation-fill-mode`

The initial investigation identified `animation-fill-mode: none` (since fixed to `forwards` on `chat.css:36`) as the cause. While that was a real defect, fixing it alone is insufficient because the render loop above remounts elements before the animation can complete regardless of fill mode.

### DOM Elements Involved

| Selector | Role |
|---|---|
| `.chat-panel` | Outer container, right column of the exercise layout |
| `.chat-messages` | Scrollable message list (flex-direction: column) |
| `.msg-row.user` | The user's sent message bubble |
| `.msg-row.peer` | The AI persona's reply bubble |
| `.chat-input-row` | Input + Send button container at the bottom |
| `.chat-textarea` | The message input field |

### Console Output

One warning appeared on page load (not directly related to the visual bug):

```
[WARNING] WebSocket connection to 'ws://localhost:8765/ws?token=...' failed:
WebSocket is closed before the connection is established.
@ http://localhost:5173/src/hooks/useWebSocket.ts:48
```

This is a transient connection attempt during initial load; the connection recovered (status bar shows "connected") and messages were successfully transmitted to the backend.

### Network Requests

No HTTP 4xx/5xx errors. All API calls succeeded:

```
POST /auth/login                           → 200 OK
GET  /exercises/active?kind=ta_office_hours → 200 OK
GET  /exercises/active?kind=pair_coding     → 200 OK
```

---

## Suspected Fixes

Two independent defects need to be addressed:

**Fix 1 — Stabilize `send` with `useCallback`** (primary fix, `useWebSocket.ts`):

```ts
// wrap send in useCallback so it has a stable reference across renders
const send = useCallback((msg: ClientMessage) => {
  const ws = wsRef.current;
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(msg));
  }
}, []);
```

This breaks the render loop: a stable `send` means the join effect no longer re-runs on every render, so `join` is only sent when the WebSocket actually reconnects, not on every state update.

**Fix 2 — CSS `animation-fill-mode: forwards`** (already applied, `chat.css:36`):

```css
/* already fixed */
animation: fadeUp 0.2s ease forwards;
```

This ensures that once the animation completes, the message holds `opacity: 1` rather than reverting. Required even after Fix 1, because without it messages would flash briefly and disappear.

---

## Screenshots

- `screenshot-after-send.png` — taken immediately after clicking Send (chat panel blank, pre-fix)
- `screenshot-chat-now.png` — taken after DOM inspection confirmed messages are present (chat panel blank, pre-fix)
- `screenshot-post-fix.png` — taken after `forwards` was added to `chat.css`; chat panel is **still blank** because the render loop remounts elements before the animation completes
