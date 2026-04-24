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

### Root Cause: CSS Animation Fill Mode Missing

The `.msg-row` elements use a `fadeUp` entrance animation:

```
animation:            0.2s fadeUp
animation-fill-mode:  none          ← BUG: should be "forwards"
opacity (base):       0
transform (base):     matrix(1, 0, 0, 1, 0, 6)  ← translateY(6px)
```

The `fadeUp` keyframe animation animates the element from `opacity: 0, translateY(6px)` → `opacity: 1, translateY(0)`. Because `animation-fill-mode` is `none`, when the 0.2s animation completes the element **reverts to its pre-animation base CSS values** — `opacity: 0`. This makes every message permanently invisible after the animation finishes.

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

## Suspected Fix

In the CSS for `.msg-row` (or wherever the `fadeUp` animation is applied), change:

```css
/* current */
animation: 0.2s fadeUp;

/* fix */
animation: 0.2s fadeUp forwards;
```

Adding `forwards` as the fill mode will hold the final keyframe state (`opacity: 1`) after the animation completes instead of reverting to the element's base `opacity: 0`.

---

## Screenshots

- `screenshot-after-send.png` — taken immediately after clicking Send (chat panel is blank)
- `screenshot-chat-now.png` — taken after DOM inspection confirmed messages are present (chat panel still blank)
