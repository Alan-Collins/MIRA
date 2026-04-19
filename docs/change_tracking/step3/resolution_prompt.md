You are fixing bugs identified by UAT for the Step 3 implementation of the AIBiL Learn project. Your context files are:

- `docs/change_tracking/step3/uat_results.md` — results of the UAT run (PASS/FAIL verdicts and evidence)
- `docs/change_tracking/step3/uat_step3.md` — the UAT script (describes expected behaviour)
- `docs/change_tracking/step3/uat_summary_claude.md` — maps UAT items to the code that was changed in Step 3

**Before doing anything else**, read all three files above. Then create `TASKS.md` in the project root listing every task you need to complete, including investigation, code fixes, new tests, and documentation. Use checkboxes (`- [ ]`). You must not consider yourself done until every checkbox is checked off.

---

## Known issues from the UAT results (start here)

### FAIL — 4.1 & 4.3: Student role inversion

Both checks show the AI responding as a TA (answering questions) instead of as a confused student (asking the TA for help). The root cause is in the student persona prompt. Investigate:
- `backend/src/aibil/personas/student.py` — `format_topics()` and how the persona prompt is constructed
- `docs/prompts/` — the student persona prompt template
- `backend/src/aibil/orchestration/chat_service.py` — how `on_chat_message` assembles the system prompt for the student branch

The student persona must clearly instruct the model to play a confused student who initiates questions about the exercise topics, not a TA who waits for and answers questions.

### Pre-condition finding — Missing Vite proxy for `/exercises`

`vite.config.ts` was missing a proxy entry for `/exercises`. This was patched manually during the UAT session to allow Section 2 tests to proceed, but the fix may not be committed. Verify the current state of `vite.config.ts` and ensure the proxy entry is present and committed.

---

## What to produce

1. **`TASKS.md`** (project root) — full task list with checkboxes; check each off as you complete it.

2. **Code fixes** — implement the minimal changes needed to resolve each failure. Follow TDD: write failing tests first, then fix the code, then confirm tests pass. Follow the project's testing policy in `CLAUDE.md`.

3. **`docs/change_tracking/step3/uat_resolutions.md`** — for each issue fixed, document:
   - Root cause
   - Files changed
   - Explanation of the fix
   - Test(s) added (if any)

4. **Run the full test suite** (`cd backend && uv run pytest` and `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`) before marking any task done. All pre-existing tests must continue to pass.

5. **Repeat the failed UAT items** — use the UAT script in `docs/change_tracking/step3/uat_step3.md` and confirm that the behavior is now classified as a success. Ask the human user to confirm if a visual check is required or if you are unsure. Consult the original UAT running prompt in `docs/change_tracking/step3/uat_prompt.md` for instructions on how the user wanted UAT to be performed.

6. **Commit all changes** with `--author="Claude_Bot <claude_bot@anthropic.com>"` and informative commit messages per project conventions (`CLAUDE.md`).

Do not stop until `TASKS.md` has every checkbox checked.
