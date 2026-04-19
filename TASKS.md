# TASKS — Step 3 UAT Re-run (items 4.1 and 4.3 only)

## Pre-flight

- [x] Read `docs/change_tracking/step3/uat_step3.md`, `uat_prompt.md`, `uat_setup.md` ✅ done at session start
- [x] Start backend server (port 8765) and verify 200
- [x] Start frontend dev server (port 5173) and verify 200
- [x] Verify ANTHROPIC_API_KEY is set
- [x] Obtain manager token

## UAT 4.1 — Student asks about active exercise topics

Pre-condition: Bash Basics is the active exercise.

- [ ] Ensure Bash Basics exercise exists and is active (via Exercise Configuration UI or API)
- [ ] Log in as admin, navigate to TA Office Hours
- [ ] Send opening message: "Hi, I'm here for office hours."
- [ ] Observe student's first reply
- [ ] Classify verdict (PASS / FAIL / ask user to confirm if ambiguous)
- [ ] Record verdict and evidence in TASKS.md

## UAT 4.3 — Default topics when no exercise is active

Pre-condition: No exercise is active (use fresh SQLite DB).

- [ ] Restart backend with `AIBIL_DB_PATH=/tmp/uat_fresh.sqlite`
- [ ] Verify backend is up on port 8765
- [ ] Log in, navigate directly to TA Office Hours URL
- [ ] Send opening message: "Hi, I'm here for office hours."
- [ ] Observe student's first reply — should ask about a default topic (list vs tuple, type hints, if __name__ == '__main__', etc.)
- [ ] Classify verdict (PASS / FAIL / ask user to confirm if ambiguous)
- [ ] Record verdict and evidence in TASKS.md

## Wrap-up

- [ ] Write verdict summary
- [ ] If any FAILs: record details for next session
- [ ] Update `docs/change_tracking/step3/uat_resolutions.md` with re-run results
- [ ] Commit results with `--author="Claude_Bot <claude_bot@anthropic.com>"`

---

## Failure notes (filled in as needed)

_None yet._
