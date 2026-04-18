You have Playwright MCP available (Microsoft Edge, headed mode). Your task is to perform a full UAT run of the Step 3 changes to this project and produce a pass/fail report.

**Pre-flight:** Follow every step in `docs/change_tracking/step3/uat_setup.md` before touching the browser. Verify each step programmatically (curl, grep, etc.) and stop with a clear error if any pre-flight check fails rather than proceeding with a broken environment.

**UAT execution:** Work through every check in `docs/change_tracking/step3/uat_step3.md` in order, section by section. For each numbered check:
- State what you are about to do
- Execute the steps using Playwright browser tools and/or curl/Bash as appropriate
- Quote the specific DOM evidence (class names, attribute values, text content) or HTTP response that determines the result
- If a visual inspection is required, ask me to confirm it for you using your browser session. Do not navigate or change your browser session while I am checking. Provide me with clear instructions of what I should check and what would be a success or failure condition. I will respond with the result and an explanation which you should record. You should then proceed to the next item unless I tell you to do something else. UAT failures will be diagnosed at the end.
- Record a verdict: **PASS**, **FAIL**, or **UNVERIFIABLE** (with a reason)

**DOM verification guidance:** The UAT script's success/failure criteria already specify the exact CSS classes and attributes to check (e.g. `card--active`, `aria-disabled`, `badge--active`). Use `browser_snapshot` or equivalent to inspect the DOM — do not rely on screenshots alone for pass/fail decisions.

**Section 4 (LLM checks):** These are non-deterministic. Assess whether the student's reply is topically consistent with the active exercise. If a reply is ambiguous, ask me to confirm whether the reply is acceptable rather than guessing. Tell me exactly what we are assessing about the reply so that I can effectively judge the language. Do not retry more than once per check.

**Section 3.1 (Loading state timing):** Navigate to the User home and snapshot immediately. If the loading state has already resolved by the time you snapshot, record it as UNVERIFIABLE with a note — do not count it as a failure.

**sqlite3 (Section 5.3):** The `sqlite3` CLI is not installed. Use the Python substitute documented in `uat_setup.md`.

**Output format:** After completing all sections, produce a summary table:

| Check | Title | Verdict | Evidence |
|---|---|---|---|
| 1.1 | Exercise Configuration card active | PASS | `class="card card--active"`, `role="button"` present |
| … | … | … | … |

List any FAILs or UNVERIFIABLEs with a brief explanation at the end. Do not consider the UAT complete until all 6 sections have a verdict for every numbered check.

Keep a list of the UAT items that need to be completed. After completing each, record that the item is complete before proceeding. Do not consider yourself to be finished until all UAT items are complete and all items in the list are marked as done.
