# UAT Resolutions — Step 3: TA Office Hours Exercise Configuration

**Date:** 2026-04-19
**Branch:** claude/changes-20260418-141024

---

## Issue 1 — FAIL 4.1 & 4.3: Student role inversion

### Root cause

`docs/prompts/student_persona.md` used first-person language in the system prompt:

> "You have come to office hours **where I am a teaching assistant**."
> "…rely solely on what **I say**…"
> "If **I do** a bad job explaining…"
> "If **I** suggest you run your code…"

In a large language model system prompt, "I" refers to the model itself. The model therefore read "I am a teaching assistant" and adopted the TA role — answering the user's questions rather than asking them as a confused student. Both 4.1 (with an active exercise) and 4.3 (no active exercise, falling back to default topics) exhibited the same failure because both paths use the same prompt template.

### Files changed

| File | Change |
|------|--------|
| `docs/prompts/student_persona.md` | Rewrote role assignment to use explicit, unambiguous language |

### Explanation of the fix

Every occurrence of first-person "I" that referred to the TA was replaced with "the teaching assistant". The opening paragraph was rewritten to:

1. Explicitly state the model's role: "You are a confused student."
2. Explicitly state the user's role: "The person you are talking to is the teaching assistant."
3. Add a direct prohibition: "You are NOT the teaching assistant."
4. Add a behavioural constraint: "Do NOT answer questions or explain concepts — you are the student asking for help, not the expert providing it."

The JSON output format section (code field, response_message) was left unchanged.

### Tests added

None. Per project testing policy, prompt template files have no testable logic and do not require new tests. The existing smoke test `test_existing_student_and_supervisor_prompts_load` in `backend/tests/test_prompt_loader.py` continues to pass and verifies the template renders without error.

---

## Pre-condition finding — Missing Vite proxy for `/exercises`

### Root cause

During Step 3 implementation, `frontend/vite.config.ts` was not updated to proxy `/exercises` requests to the backend. Without this entry, all `/exercises` API calls from the Vite dev server returned HTML (a 200 with the Vite SPA fallback), causing a JSON parse error on the Exercise Configuration page.

### Files changed

| File | Change |
|------|--------|
| `frontend/vite.config.ts` | Added `'/exercises': BACKEND` to the proxy map |

### Explanation of the fix

The proxy entry was added during the UAT session (manual patch by the tester) and is already present in the committed `vite.config.ts`. No further code change is required; this entry is verified to exist on the branch.

### Tests added

None. `vite.config.ts` is a build tool configuration file with no testable logic.

---

## Test suite results after fixes

| Suite | Result |
|-------|--------|
| Backend (`uv run pytest`) | **91 passed** |
| Frontend (`npm test`) | **179 passed** |
