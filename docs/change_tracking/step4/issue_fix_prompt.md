You have been given a code review document at `docs/change_tracking/step4/issue_predictions.md` that lists seven predicted bugs in recent changes to this codebase. Your job is to work through each issue, verify it is real, and fix it.

## Before you start

Read `docs/change_tracking/step4/issue_predictions.md` in full. Then read `docs/change_tracking/step4/summary.md` to understand what was changed in step 4 so you have context for the issues. Then write a `TASKS.md` file at the repo root listing every step you plan to take — one line per issue, plus a final line for running the full test suites. Use checkboxes (`- [ ]`). Do not begin any fixes until TASKS.md is written.

## For each issue

1. **Verify the issue is real.** Read the relevant source files identified in the issue description. Confirm with your own eyes that the problematic code is there and that the issue description is accurate. If the issue turns out to be incorrect (already fixed, not actually reachable, or based on a misreading of the code), do not make any code changes — instead document your finding in `docs/change_tracking/step4/issue_fix_report.md` and move on.

2. **Fix the issue.** Make the minimal change described in the "How to fix" section of the issue. Follow the project's TDD workflow (described in CLAUDE.md): write or update tests first where applicable, confirm they fail, implement the fix, confirm they pass.

3. **Update TASKS.md.** Check off the completed item.

4. **Append to `docs/change_tracking/step4/issue_fix_report.md`.** For each issue write a short section (use the issue number and title as a heading) that records: whether the issue was confirmed real or not, what you changed (file paths and a brief description), and the before/after test results. If the issue was a false alarm, say so and explain why.

## After all issues are addressed

Run the full backend and frontend test suites and record the results in `issue_fix_report.md`:

```bash
# Backend
cd backend && uv run pytest

# Frontend
cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test
```

Then check off the final task in TASKS.md.

## Commit

Once all fixes are in and tests pass, commit the changes following the project's commit conventions (see CLAUDE.md): use `--author="Claude_Bot <claude_bot@anthropic.com>"` and write a concise, informative subject line.

## Constraints

- Do not fix issues that turn out to be false alarms — document the finding instead.
- Do not add features or refactor beyond what is needed to fix each specific issue.
- Do not consider yourself done until every item in TASKS.md is checked off.
