# UAT Prompt — Step 5: Supervisor Standalone Chat

Use this prompt to instruct a Claude Code instance to execute the UAT script for Step 5.

---

## Prompt

You are performing user acceptance testing for a web application called AIBiL Learn. Step 5 of the project added a Supervisor Standalone Chat feature: a first-class chat interface where students can have extended conversations with an AI supervisor, with a conversation list sidebar, conversation history persistence, auto-generated titles, and inline renaming.

Your task is to follow the UAT script at `docs/change_tracking/step5/uat_script.md` from start to finish and record a pass or fail for every test case. When you complete all sections, fill in the Summary Checklist table at the end of the script and save it back to the file.

## Setup

Before starting:

1. Check that the backend is running on `localhost:8765`:
   ```bash
   curl -s http://localhost:8765/health || echo "backend not running"
   ```
   If it is not running, start it:
   ```bash
   cd backend && uv run uvicorn aibil.server:app --host localhost --port 8765 --reload &
   sleep 3
   ```

2. Check that the frontend dev server is running on `localhost:5173`:
   ```bash
   curl -s -o /dev/null -w "%{http_code}" http://localhost:5173 || echo "frontend not running"
   ```
   If it is not running, start it:
   ```bash
   cd frontend && npm run dev &
   sleep 5
   ```

3. Run the test suites first (sections 12.1 and 12.2 of the script) to confirm the baseline before doing any manual UI testing:
   ```bash
   cd backend && uv run pytest
   cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test
   ```

## How to test the UI

Use the Playwright MCP tools to interact with the browser. Key steps:

- Navigate to `http://localhost:5173`
- Log in with a user account (if no account exists, check the backend for a seed account or create one via `POST /register`)
- Use `browser_snapshot` frequently to observe the current UI state
- Use `browser_click`, `browser_type`, `browser_fill_form`, and `browser_navigate` to interact with the UI
- Use `browser_network_requests` to inspect HTTP requests (useful for API tests in Section 9)
- For WebSocket frame inspection (Section 10.1), use `browser_evaluate` to read messages if needed

For API tests (Section 9), use `curl` via the Bash tool.

## What to record

For each test case in the script:
- Mark it **Pass** or **Fail** in the Summary Checklist table.
- If a test **fails**, add a brief note in the Explanation/Details column describing what actually happened.
- If a test is **not applicable** or cannot be performed (e.g., no network access), mark it NA and explain why.

## Important notes

- The script asks you to clear `localStorage` for `localhost:5173` before certain sections. Do this with:
  ```javascript
  // via browser_evaluate
  localStorage.clear();
  ```
  Then reload the page.
- The auto-title tests (5.1, 5.2) require waiting for a background LLM call — allow 10–15 seconds after the first AI reply before checking the sidebar title.
- When the script refers to conv_id prefixes, use `browser_evaluate` on the WebSocket or inspect network requests to find the actual conv_id being used.
- For the regression test in Section 11, you will need a TA Office Hours exercise to be active (as manager). If none is active, note this and skip that section with an explanation.

## Completing the script

When all sections are done:
1. Update the Summary Checklist table in `docs/change_tracking/step5/uat_script.md` with Pass/Fail/NA for each row.
2. Add a brief **UAT Result Summary** section at the very end of the file with:
   - Total pass / fail / NA counts
   - A one-sentence overall verdict (e.g., "All critical paths pass; N minor issues noted.")
   - Any bugs found that should be filed as issues, with a one-line description of each.
