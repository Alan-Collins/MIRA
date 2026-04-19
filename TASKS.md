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
- [x] Classify verdict (PASS / FAIL / ask user to confirm if ambiguous)
- [x] Record verdict and evidence in TASKS.md

### FAIL — 4.1 details

**Verdict:** FAIL (user-confirmed)

**Student reply:** "Hey! Good to see you. What's going on? What topic are you confused about today?"

**Why it fails:** The student asked the TA what the TA is confused about, positioning itself as the helper waiting to explain. This is TA role behaviour. The student should have opened by naming its own confusion about a Bash topic (pipes, stdin/stdout/stderr, or quoting).

**Root cause (post-fix):** The prompt rewrite was not sufficient. The model is still defaulting to an interrogative helper stance rather than a student presenting confusion. The new prompt says "Do NOT answer questions or explain concepts" but does not explicitly say "open by stating what YOU are confused about". The model needs stronger direction to *initiate* with a specific topic and confession of confusion, not a question directed at the TA.

**Files to revisit:** `docs/prompts/student_persona.md` — the opening instruction must tell the model to immediately state a topic and ask for help, not ask the TA what the TA needs.

**Active exercise at test time:** Bash Basics (id=9), topics: "The difference between single and double quotes in Bash", "How pipes work", "What stdin, stdout, and stderr are". No manager_prompt.

## UAT 4.3 — Default topics when no exercise is active

Pre-condition: No exercise is active (use fresh SQLite DB).

- [ ] Restart backend with `AIBIL_DB_PATH=/tmp/uat_fresh.sqlite`
- [ ] Verify backend is up on port 8765
- [ ] Log in, navigate directly to TA Office Hours URL
- [ ] Send opening message: "Hi, I'm here for office hours."
- [ ] Observe student's first reply — should ask about a default topic (list vs tuple, type hints, if __name__ == '__main__', etc.)
- [x] Classify verdict (PASS / FAIL / ask user to confirm if ambiguous)
- [x] Record verdict and evidence in TASKS.md

### PASS — 4.3 details

**Verdict:** PASS (unambiguous — no user confirmation required)

**Active exercise:** None (fresh SQLite DB `/tmp/uat_fresh.sqlite`)

**Student reply:** "Hi! Yeah, I'm really confused about something from class and was hoping you could help me out. I've been struggling with understanding `if __name__ == '__main__':` and why we're supposed to use it in Python. Like, I see it in a bunch of example code, but I don't really get what it does or when I actually need to put it in my programs. Could you explain that to me?"

**Why it passes:** Student presents its *own* confusion, names one of the hardcoded default TOPICS (`if __name__ == '__main__':` and why it is used in Python), and asks the TA to explain it. Role is clearly that of a confused student, not a helper.

**Navigation note:** The TA card was greyed-out (no active exercise), so the view was reached by dispatching `new CustomEvent('aibil:navigate', { detail: 'ta-office-hours' })` from the browser, per the UAT script's bypass instruction.

## Wrap-up

- [x] Write verdict summary
- [x] If any FAILs: record details for next session
- [x] Update `docs/change_tracking/step3/uat_resolutions.md` with re-run results
- [ ] Commit results with `--author="Claude_Bot <claude_bot@anthropic.com>"`

---

## Re-run verdict summary

| Check | Verdict |
|-------|---------|
| 4.1 — Student asks about active exercise topics | **FAIL** (user-confirmed) |
| 4.3 — Default topics when no exercise active | **PASS** |

---

## Failure details for next session

### FAIL 4.1 — Student first-turn initiation not working with exercise topics

**Evidence:** Student replied "Hey! Good to see you. What's going on? What topic are you confused about today?" — open-ended TA-style prompt directed at the user.

**Root cause:** The prompt rewrite removed "I am a teaching assistant" ambiguity, which fixed 4.3. But for 4.1, the model still doesn't reliably open by naming a specific topic from the exercise list as its own confusion. The instruction "pick a topic at random from the list below, tell the teaching assistant you are confused about it" is present but the model is not following it on the first turn when exercise topics are in scope.

**Hypothesis:** The model defaults to an open-ended question when it doesn't have a strong enough constraint on first-turn behaviour. The default TOPICS list (used in 4.3) may be more "student-flavoured" in phrasing, giving the model a stronger cue; exercise topics like "How pipes work" are more neutral and may not trigger the same behaviour.

**Fix required in:** `docs/prompts/student_persona.md`

**Suggested addition** (after the topics block):
> "Your very first reply must open by naming one of the topics above as something you personally are confused about — for example: 'Hey, I'm confused about [topic]. Could you explain it to me?' Do not ask the teaching assistant what they want to cover or what they need help with."

**Test conditions for re-run:**
- Active exercise: "Bash Basics" (kind=ta_office_hours) with topics: "The difference between single and double quotes in Bash", "How pipes work", "What stdin, stdout, and stderr are". No manager_prompt.
- Opening message: "Hi, I'm here for office hours."
- Success: Student names one of the three Bash topics as its own confusion and asks the TA to explain it.
- Failure: Student asks what the TA needs help with or what topic the TA is confused about.
