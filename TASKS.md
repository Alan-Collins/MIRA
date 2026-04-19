# TASKS — Step 3 UAT Bug Resolution

## Investigation

- [x] Read `docs/change_tracking/step3/uat_results.md`
- [x] Read `docs/change_tracking/step3/uat_step3.md`
- [x] Read `docs/change_tracking/step3/uat_summary_claude.md`
- [x] Inspect `backend/src/aibil/personas/student.py` — `format_topics()` logic correct; not the root cause
- [x] Inspect `docs/prompts/student_persona.md` — root cause found: "where I am a teaching assistant" causes role inversion (see below)
- [x] Inspect `backend/src/aibil/orchestration/chat_service.py` — system prompt assembly is correct; the prompt template text is the defect
- [x] Inspect `frontend/vite.config.ts` — `/exercises` proxy already committed; no action needed

## Fixes

- [x] Fix `docs/prompts/student_persona.md` — rewrite role assignment so the model cannot read "I" as itself being the TA
- [x] Run full backend test suite (`cd backend && uv run pytest`) — 91 passed
- [x] Run full frontend test suite (`npm test`) — 179 passed

## Documentation

- [x] Write `docs/change_tracking/step3/uat_resolutions.md`

## Commit

- [x] Commit all changes with `--author="Claude_Bot <claude_bot@anthropic.com>"`

---

## Root cause notes

### FAIL 4.1 & 4.3 — student role inversion

`student_persona.md` contained:

> "You are a student … You have come to office hours **where I am a teaching assistant**."

In an LLM system prompt "I" refers to the model, so the model read "I am a teaching assistant" and behaved accordingly — answering questions rather than asking them.

**Fix:** Replace the ambiguous phrasing with explicit, unambiguous role labels:
- "You are the student. The person you are talking to is the teaching assistant."
- Add a clear prohibition: "Do NOT act as the teaching assistant."

### Pre-condition finding — Vite proxy for `/exercises`

`vite.config.ts` already has `'/exercises': BACKEND` committed on this branch. No code change needed; only documentation required.
