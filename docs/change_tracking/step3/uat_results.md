# UAT Results — Step 3: TA Office Hours Exercise Configuration

**Date:** 2026-04-18/19
**Tester:** Claude (automated Playwright run)
**Branch:** claude/changes-20260418-141024

---

## Summary Table

| Check | Title | Verdict | Evidence |
|---|---|---|---|
| 1.1 | Exercise Configuration card active | **PASS** | `class="card card--active"`, `role="button"`, no `aria-disabled`, no badge; clicking navigated to Exercise Configuration page |
| 2.1 | Exercise Configuration page empty state | **PASS** | `<button>New exercise</button>` present, `<p>No exercises yet.</p>` present, no error messages |
| 2.2 | Create Python Fundamentals exercise | **PASS** | Exercise appeared in list with `class="exercise-card "` (no `exercise-card--active`), no `badge--active` |
| 2.3 | Create Bash Basics exercise | **PASS** | Both exercises in list, both `class="exercise-card "`, zero `badge--active` elements |
| 2.4 | Activate Python Fundamentals | **PASS** | Python Fundamentals: `class="exercise-card exercise-card--active"`, `badge badge--active` "Active"; Bash Basics: no active class; exactly one `badge--active` |
| 2.5 | Activate Bash Basics deactivates first | **PASS** | Bash Basics: `class="exercise-card exercise-card--active"`, "Active" badge; Python Fundamentals: `class="exercise-card "`, no badge |
| 2.6 | Edit exercise — update title | **PASS** | Form pre-filled correctly; title updated to "Python Fundamentals — Updated" in list |
| 2.7 | Edit exercise — clear nullable field | **PASS** | Manager prompt cleared; re-opening form shows `textarea value=""` (old text not present) |
| 2.8 | Back navigation | **PASS** | Back button returned to Manager home (`h1="AIBiL Learn — Manager"`) |
| 2.9 | Error feedback on save failure | **PASS** | `<p class="error-message">Save failed (502)</p>` shown; form stayed open; no phantom exercise |
| 3.1 | TA card "Not currently active" | **PASS** (loading: UNVERIFIABLE) | Resolved state: `class="card card--inactive"`, `aria-disabled="true"`, `<span class="badge">Not currently active.</span>`, no `role="button"`. Loading state resolved before snapshot could be taken. |
| 3.2 | TA card shows exercise title | **PASS** | `class="card card--active"`, `role="button"`, `aria-disabled="false"`, `<p>Bash Basics</p>` subtitle |
| 4.1 | Student asks about active exercise topics | **FAIL** | Student replied "What's been confusing you in the course?" — acting as TA, not as confused student asking about Bash topics (user-confirmed FAIL) |
| 4.2 | Manager prompt constrains student behavior | **PASS** | Student declined Bash question, redirected to Python topics from exercise: "pipes aren't one of the topics I'm supposed to ask about today" (user-confirmed PASS) |
| 4.3 | Default topics when no exercise active | **FAIL** | Student replied "Hi! Of course, I'm happy to help. What's confusing you?" — same role inversion as 4.1; did not ask about hardcoded default topics |
| 5.1 | GET /exercises/active accessible to users | **PASS** | Browser User home request returned HTTP 200; backend route uses `require_auth` (not `require_role("manager")`) |
| 5.2 | GET /exercises blocked for unauthenticated | **PASS** | Unauthenticated: HTTP 401 `{"detail":"Not authenticated"}`; manager token: HTTP 200 JSON array |
| 5.3 | user_id stored on sessions | **PASS** | SQLite query: `('main-uat43b', 'student', 'admin')` — `user_id` column populated, not NULL |
| 6.1 | Login still works for both roles | **PASS** | Logged out, re-logged in as admin, landed on `h1="AIBiL Learn — Manager"` |
| 6.2 | Supervisor chat still opens | **PASS** | Supervisor popup opened as separate tab titled "Supervisor Chat"; supervisor responded to message |
| 6.3 | Code execution still works | **PASS** | Code panel populated with `question.py` decorator example; terminal output: `Something before / Hello! / Something after` |
| 6.4 | Clear chat still works | **PASS** | "History cleared." in chat; code panel → "No code loaded." (`untitled.py`); terminal → "No output yet" |

**Result: 19 PASS, 2 FAIL, 1 UNVERIFIABLE (loading state only — resolved state passed)**

---

## FAILs and UNVERIFIABLEs

### Pre-condition finding: Missing Vite proxy for `/exercises`

`vite.config.ts` only proxied `/auth` to the backend. All `/exercises` requests from the frontend went to the Vite dev server (returning HTML), causing a JSON parse error displayed on the Exercise Configuration page. Fixed by adding `'/exercises': BACKEND` to the Vite proxy during this UAT session so that Section 2 could be tested at all. This is a Step 3 omission — ExerciseConfigView was added without updating the dev proxy config.

### FAIL — 4.1: Student asks about active exercise topics

The AI responded in the TA role ("What's been confusing you in the course? Pick a topic and let me know what you're struggling with.") instead of the student role (asking the TA for help with a topic from the active exercise). The student persona prompt is not correctly establishing the confused-student role. Check 4.3 exhibits the same failure with the same root cause.

### FAIL — 4.3: Default topics when no exercise active

With no active exercise, the AI again replied "Hi! Of course, I'm happy to help. What's confusing you about the material?" rather than asking about the hardcoded default topics (list vs tuple, type hints, `if __name__ == '__main__'`, etc.). Same role inversion as 4.1.

### UNVERIFIABLE — 3.1: Loading state timing

The "Loading…" subtitle on the TA card resolved before the first Playwright snapshot could be captured after navigation. The resolved (inactive) state was correctly verified as PASS (`card--inactive`, `aria-disabled="true"`, "Not currently active." badge, no `role="button"`). The loading guard's presence cannot be confirmed or denied by this test run.
