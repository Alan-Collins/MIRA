# Step 5 UAT Bug-Fix Session

## Context

UAT was performed on the Step 5 "Supervisor Standalone Chat" feature (branch `claude/changes-20260424-070211`). Three bugs were identified. Fix all three, following the TDD workflow in CLAUDE.md (write failing test → implement → confirm green → full suite). Write a summary of changes you make and tests you add to the file `docs/change_tracking/step5/fix_summary.md`.

The UAT results are in `docs/change_tracking/step5/uat_script.md` (Summary Checklist and UAT Result Summary sections) if you need further detail on any failure.

---

## Bug 1 — [Critical] Missing `/conversations` proxy rule in Vite dev config

**Affected tests:** 3.1, 7.1, 7.3, 8.2, A.1, A.2

**Root cause:** `frontend/vite.config.ts` has a `proxy` block that forwards certain paths to the backend, but `/conversations` is not included. When the frontend calls `GET /conversations?kind=supervisor_standalone` or `PATCH /conversations/<id>`, Vite intercepts the request and returns the SPA HTML (or a 404). The JSON parse fails, the catch block runs, and `conversations` state stays `[]`. All sidebar content, the auto-title visibility, and the inline rename feature are broken in the dev environment as a result.

**Fix:** Add `/conversations` to the Vite proxy config so that both `GET /conversations*` and `PATCH /conversations/*` are forwarded to `http://localhost:8765`.

Look at the existing proxy entries in `frontend/vite.config.ts` to understand the pattern, then add an entry that covers `/conversations` (and sub-paths). The entry should follow exactly the same pattern as the entries already there.

**Testing note:** `vite.config.ts` has no testable logic (per CLAUDE.md policy), so no new test is required for this file change itself. However, after applying the fix, manually verify in the running app that:
- The sidebar populates on initial load.
- The inline rename PATCH succeeds (check Network tab — expect 200, not 404).

Run the full frontend test suite to confirm no regressions:
```
cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test
```

---

## Bug 2 — [High] `_generate_auto_title` stores empty string

**Affected tests:** 5.1, 5.2

**Root cause:** `backend/src/aibil/orchestration/chat_service.py` contains a `_generate_auto_title` method. It calls the Claude API to generate a short conversation title, but the LLM returns an empty string for the tested conversations. After `title.strip()`, the result is `""`, which is then written to the database — so the sidebar continues to show the fallback "Conversation N" even after the first exchange.

**Diagnosis steps:**

1. Read `_generate_auto_title` in `chat_service.py` and inspect:
   - The prompt it sends to the LLM (look at the `docs/prompts/` file it loads, if any, or the inline prompt string).
   - The model and parameters used (temperature, max_tokens).
   - How it handles a blank or whitespace-only response from the LLM.

2. Likely causes (investigate in order):
   - The prompt does not clearly instruct the model to output only the title text (model may output nothing, or output a reasoning preamble that gets stripped).
   - `max_tokens` is set too low, truncating the output before any content is emitted.
   - The method silently swallows an API error and falls through to an empty string.
   - The method checks `if title:` before storing but the model genuinely returns whitespace.

**Fix:** After diagnosing the actual cause, apply the minimal fix. Common resolutions:
- Strengthen the prompt to explicitly instruct the model to reply with *only* the title (5 words or fewer, no punctuation, no preamble).
- Raise `max_tokens` if it is unreasonably low for a short title.
- Add a guard: if the stripped result is empty, log a warning and do not overwrite an existing non-empty title (leave the fallback in place rather than storing `""`).

**TDD:**
- The existing tests in `backend/tests/test_conversation_list.py` (or wherever auto-title tests live) should cover title generation. Find and read them first.
- Write a new test (or extend an existing one) that asserts `_generate_auto_title` stores a non-empty string when the LLM returns a valid response, and that it does *not* overwrite with an empty string when the LLM returns blank.
- Confirm the test fails before your fix, then passes after.

Run the full backend suite:
```
cd backend && uv run pytest
```

---

## Bug 3 — [Low] Disconnect banner duplicates on every WebSocket retry

**Affected test:** C.1 (secondary behavior)

**Root cause:** `SupervisorStandaloneView` (somewhere in `frontend/src/`) appends a "Connection lost – retrying in N s…" system message to the chat panel every time the WebSocket status transitions to `disconnected`. Because the WebSocket client retries every ~3 seconds, this message accumulates indefinitely — hundreds of duplicate banners appear in the chat.

**Fix:** The disconnect message should appear at most once at a time. Two acceptable approaches:
1. **Replace instead of append:** Keep a ref or state flag (`disconnectMsgShown`). When the status becomes `disconnected`, set the flag and add the message only if it is not already present. When the status returns to `connected`, clear the flag (and optionally remove the banner).
2. **Deduplicate by ID:** Give the disconnect system message a stable `id` (e.g., `"disconnect-banner"`). When appending, first filter out any existing message with that id, then append the new one.

Either approach is acceptable; choose whichever fits the existing message-list data model best.

**TDD:**
- Find the existing tests for `SupervisorStandaloneView` or the WebSocket hook it uses.
- Write a test that simulates two consecutive `disconnected` status transitions (e.g., via the mock WebSocket) and asserts that the chat message list contains exactly one disconnect banner (not two).
- Confirm the test fails before the fix, passes after.

Run the full frontend suite:
```
cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test
```

---

## Commit Instructions

- Commit each bug fix separately with a descriptive message.
- Use `--author="Claude_Bot <claude_bot@anthropic.com>"` on every commit.
- Subject line ≤ 72 chars; add a body only if extra context is needed.

Example subject lines:
- `fix: add /conversations proxy rule to Vite dev config`
- `fix: prevent _generate_auto_title from storing empty title string`
- `fix: show disconnect banner once instead of on every retry`

---

## Done Criteria

All of the following must be true before considering this session complete:

- [ ] `frontend/vite.config.ts` proxies `/conversations` to the backend.
- [ ] `_generate_auto_title` no longer stores an empty string; the sidebar shows a meaningful auto-generated title after the first exchange.
- [ ] The disconnect banner appears exactly once in the chat panel regardless of how many retry cycles occur.
- [ ] `cd backend && uv run pytest` — all tests pass.
- [ ] `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` — all tests pass.
- [ ] `PROGRESS.md` is updated.
- [ ] `docs/change_tracking/step5/fix_summary.md` is written with a summary of changes you made to fix the bugs found in UAT.
