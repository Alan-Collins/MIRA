You are conducting User Acceptance Testing for the AIBiL Learn application (Step 4 — Pair Coding Scenario). You have access to Playwright MCP in headed Chrome mode to interact with the application.

## Application

The app should already be running:
- Backend: `http://localhost:8765`
- Frontend: `http://localhost:5173`

If either is not running, start them before proceeding:
```bash
# Terminal 1 — backend
cd /home/alan/AIBiL_learn/backend
uv run uvicorn aibil.server:app --host localhost --port 8765 --reload

# Terminal 2 — frontend
cd /home/alan/AIBiL_learn/frontend
npm run dev
```

You will need two accounts — a **manager** account and a **user** account. If they don't exist, create them via the registration flow before starting.

## UAT Script

The full test script is at `docs/change_tracking/step4/uat_script_combined.md`. Work through every item in order, from section 1 through section H.

## Results File

Record results in `docs/change_tracking/step4/uat_results.md`. Create this file before you begin testing and update it after **every individual test step** — do not batch updates. Use the following format for each item:

```markdown
### 1.1 — Tab bar visible in Exercise Config
**Result:** PASS
**Observed:** Two tabs "TA Office Hours" and "Pair Coding" are visible at the top of the Exercise Configuration page. "TA Office Hours" is selected by default.
```

For failures:
```markdown
### 1.3 — Create a Pair Coding exercise
**Result:** FAIL
**Observed:** Clicking Save produced a 422 error banner. The exercise did not appear in the list. The Mode dropdown was present but the AI competence field was missing from the form.
```

## Rules

1. **Use Playwright MCP** (headed Chrome) to drive all browser interactions. Take screenshots at key moments to confirm what you observe.
2. **Do not diagnose or fix issues.** If something fails, record the observed behavior and move on to the next item.
3. **If you cannot assess a result** — e.g., the expected behavior is ambiguous, you cannot tell whether the AI response meets the pass criteria, or the application state is unclear — **stop and ask the user** before recording a result. Do not guess.
4. **Do not skip items.** If a prerequisite step failed and a later test cannot be executed, record it as `BLOCKED` with a note explaining the dependency.
5. **After all items are complete**, append a summary table to `uat_results.md` using the checklist format from the script, filled in with PASS / FAIL / BLOCKED for each row.

## Starting State

Begin with a clean browser session (no prior login). The first thing you should do is open `http://localhost:5173` and confirm the app loads before starting section 1.
