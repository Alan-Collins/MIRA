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

After committing the `student_persona.md` fix, UAT items 4.1 and 4.3 were re-run using Playwright against live servers.

### Summary table

| Check | Title | Verdict | Evidence |
|---|---|---|---|
| 4.1 | Student asks about active exercise topics | **FAIL** | Student replied "Hey! Good to see you. What's going on? What topic are you confused about today?" — still interrogating the TA rather than presenting student confusion. User-confirmed FAIL. |
| 4.3 | Default topics when no exercise is active | **PASS** | Student replied "Hi! Yeah, I'm really confused about something from class and was hoping you could help me out. I've been struggling with understanding `if __name__ == '__main__':` and why we're supposed to use it in Python… Could you explain that to me?" — correct student role, correct default topic. |

### Analysis of partial fix

The prompt rewrite resolved 4.3 but not 4.1. Both checks use the same template and the same code path — the difference is the topic list injected by `format_topics()`.

- **4.3 (PASS):** No active exercise → default `TOPICS` list used. The model correctly adopted the confused-student role.
- **4.1 (FAIL):** Bash Basics exercise active → exercise topics used. The model reverted to asking the TA what they need help with.

The prompt fix was necessary but not sufficient for 4.1. The model still does not reliably *initiate* with a specific topic from the exercise list — it defaults to an open-ended question directed at the TA rather than presenting its own confusion.

### Root cause of remaining 4.1 failure

The current prompt instructs the model to "pick a topic at random from the list below, tell the teaching assistant you are confused about it, and ask them to explain it to you." It also says "Do NOT answer questions or explain concepts." However, the model's first-turn behaviour still defaults to asking an open-ended question ("What topic are you confused about today?"), which satisfies neither the role nor the topic constraint.

The fix needs to be stronger on *first-turn initiation*. The prompt must make it unambiguous that the model's very first reply must:
1. State a specific topic from the list as the student's own source of confusion
2. Ask the TA to explain that specific topic

Suggested additional instruction (to add to `student_persona.md`):
> "Your very first reply must open by naming one of the topics above as something you personally are confused about — for example: 'Hey, I'm confused about [topic]. Could you explain it to me?' Do not ask the teaching assistant what they want to cover or what they need help with."

### Next action required

Fix `docs/prompts/student_persona.md` again to add the first-turn initiation instruction above. Re-run UAT 4.1 after the fix.
