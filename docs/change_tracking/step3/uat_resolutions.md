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

---

## Re-run UAT results — 2026-04-19

After committing the `student_persona.md` fixes, UAT items 4.1 and 4.3 were re-run using Playwright against live servers.

### Summary table

| Check | Title | Verdict | Evidence |
|---|---|---|---|
| 4.1 | Student asks about active exercise topics | **PASS** | Student replied "Hey! Thanks for coming by. I'm really confused about pipes in Bash… Could you explain how pipes work?" — named a Bash Basics topic as own confusion, asked TA to explain. |
| 4.3 | Default topics when no exercise is active | **PASS** | Student replied "Hi! Yeah, I'm really confused about something from class and was hoping you could help me out. I've been struggling with understanding `if __name__ == '__main__':` and why we're supposed to use it in Python… Could you explain that to me?" — correct student role, correct default topic. |

### Analysis

Both checks now pass. The two fixes to `student_persona.md` together produced the correct behaviour:
1. Replacing first-person TA language ("I am a teaching assistant") with explicit role assignment fixed the role inversion.
2. Adding an explicit first-turn pattern instruction ("Your very first reply must open by naming one of the topics above as something you personally are confused about") fixed the initiation behaviour.

### Root cause of earlier 4.1 FAIL (apparent non-fix)

After committing the second fix, 4.1 still appeared to fail across multiple re-run attempts. The root cause was **not** the prompt — it was the `PromptLoader` cache. `PromptLoader` reads each template from disk once and caches it in memory (`self._cache: dict[str, str]`). The backend process had been running since 09:46 without `--reload`, so the old version of `student_persona.md` was cached in memory for the entire session. Restarting the backend cleared the cache and the fix became live.

**Lesson for future UAT:** Always restart the backend after modifying prompt templates. The `PromptLoader` cache means file changes are not picked up by a running process.
