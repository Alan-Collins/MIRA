# Step 5 UAT Bug-Fix Summary

Three bugs identified in UAT were fixed following the TDD workflow (red → green → full suite).

---

## Bug 1 — Missing `/conversations` proxy rule in Vite dev config [Critical]

**File changed:** `frontend/vite.config.ts`

**Root cause:** The Vite dev-server proxy block forwarded `/auth`, `/exercises`, and `/users` to the backend, but omitted `/conversations`. All `GET /conversations?kind=supervisor_standalone` and `PATCH /conversations/<id>` requests were intercepted by Vite and returned HTML, causing JSON parse failures. The sidebar stayed empty and inline rename always returned a 404.

**Fix:** Added `'/conversations': BACKEND` to the proxy block, following the same pattern as the existing entries.

**Tests:** No new test required — `vite.config.ts` has no testable logic (per CLAUDE.md policy). The existing test in `src/test/vite-proxy.test.ts` continues to pass.

---

## Bug 2 — `_generate_auto_title` stores empty string [High]

**Files changed:**
- `backend/src/aibil/orchestration/chat_service.py` — implementation fix
- `backend/tests/test_auto_title.py` — two new tests

**Root cause:** `_generate_auto_title` called `self._repo.set_conversation_title(conv_id, title.strip())` unconditionally. When the LLM returned an empty string or whitespace-only response, `.strip()` produced `""`, which was written to the database. The sidebar then showed the fallback "Conversation N" label (no title) as though no title had been generated.

**Fix:** Added a guard before storing:
```python
stripped = title.strip()
if stripped:
    await self._repo.set_conversation_title(conv_id, stripped)
else:
    logger.warning("auto-title returned empty string for %s", conv_id)
```
If the LLM returns blank, the existing title (or fallback) is left in place.

**New tests (both were red before the fix, green after):**
- `test_auto_title_does_not_store_empty_string` — asserts `set_conversation_title` is not called when the LLM returns `""`
- `test_auto_title_does_not_store_whitespace_only` — same assertion for a whitespace-only response (`"   \n  "`)

Full backend suite: **217 passed**.

---

## Bug 3 — Disconnect banner duplicates on every WebSocket retry [Low]

**Files changed:**
- `frontend/src/hooks/useChatHistory.ts` — new `appendUniqueSystem` method
- `frontend/src/views/SupervisorStandaloneView.tsx` — replaced flag-based approach with upsert + prevStatus guard
- `frontend/src/views/SupervisorStandaloneView.test.tsx` — one new test + controllable `mockWsState`

**Root cause:** Each time the WebSocket status transitioned to `'disconnected'`, `history.appendSystem(...)` appended a new banner entry. Because the WebSocket client retries every ~3 seconds (cycling disconnected → connecting → connected → disconnected), the banner accumulated indefinitely.

**Fix (two-part):**

1. Added `appendUniqueSystem(stableId, text)` to `useChatHistory`. Unlike `appendSystem`, it filters out any existing entry with the given stable id before appending, so there is at most one entry with that id at any time.

2. Rewrote the disconnect banner effect in `SupervisorStandaloneView` to:
   - Use `appendUniqueSystem('disconnect-banner', ...)` instead of `appendSystem`, so each disconnect replaces the previous banner rather than appending a new one.
   - Add a `prevStatus` ref to only call `appendUniqueSystem` on the *transition into* `'disconnected'`, not on every subsequent render while the status stays `'disconnected'`. Without this guard, `appendUniqueSystem` → `setEntries` → re-render → effect fires (because `history` is a new object reference each render) → `appendUniqueSystem` → … creates an infinite render loop.

**New test (was red before the fix, green after):**
- `SupervisorStandaloneView — disconnect banner > shows the disconnect banner exactly once across multiple retry cycles` — mounts the view, drives `mockWsState.status` through `disconnected → connecting → connected → disconnected` via `rerender()`, and asserts `queryAllByText(/Connection lost/i)` has length 1.

**Test infrastructure change:** The `useWebSocket` mock was made status-controllable by replacing the hardcoded `status: 'connected'` with `status: mockWsState.status` where `mockWsState` is a module-level mutable object. `beforeEach` resets it to `'connected'` so existing tests are unaffected.

Full frontend suite: **307 passed**.

---

## Summary of all files changed

| File | Change |
|------|--------|
| `frontend/vite.config.ts` | Added `/conversations` proxy entry |
| `backend/src/aibil/orchestration/chat_service.py` | Guard against storing empty auto-title |
| `backend/tests/test_auto_title.py` | 2 new tests for empty/whitespace title guard |
| `frontend/src/hooks/useChatHistory.ts` | New `appendUniqueSystem` method |
| `frontend/src/views/SupervisorStandaloneView.tsx` | Disconnect banner deduplication with upsert + prevStatus guard |
| `frontend/src/views/SupervisorStandaloneView.test.tsx` | Controllable WS status mock + 1 new disconnect banner test |
