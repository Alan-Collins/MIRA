# Step 4 UAT — Resolutions and Follow-up Notes

**Date:** 2026-04-21
**Source:** Review of `uat_results.md` against `uat_script_combined.md`

All 37 test cases were marked PASS. The notes below identify observations embedded in the results that point to latent issues or gaps worth following up on before shipping.

---

## Issue 1 — Internal temp filename does not match UI filename (latent bug)

**Severity:** Low-medium  
**Discovered via:** Aside in result A.1, corroborated by result 3.7  
**Test status:** PASS (A.1 passed because the header badge and terminal stdin line both display `solution.py`)

### What was observed

During test 3.7 (runtime error), the Python traceback in the terminal revealed the actual file path on disk as `/tmp/.../question.py`. The code panel header badge and the terminal stdin display both show `solution.py`, so test A.1 (which checks whether those two UI elements match each other) was correctly passed.

However, the *real* filename used by the backend for code execution is `question.py`, not `solution.py`. The backend appears to be writing the submitted code to a temp file named `question.py` while the frontend labels it `solution.py`.

### Why this matters

When a student's code raises an exception, Python's traceback includes the file path:

```
File "/tmp/<session>/question.py", line 3, in <module>
    print(1 / 0)
ZeroDivisionError: division by zero
```

The student sees `question.py` in the error message, but the editor header says `solution.py`. This mismatch is confusing — a student debugging their code will read the traceback and wonder why it references a file they have never seen.

### Recommended action

Audit the backend code execution path to find where the temp file is created and named. Either:
- Change the temp filename to `solution.py` to match the UI label, or
- Change the UI label to match whatever filename the backend uses.

The fix should be consistent: the name in the traceback, the name in the terminal stdin line, and the name in the code panel header badge should all agree.

---

## Issue 2 — Section 5.2 Case A not directly exercised

**Severity:** Very low (testing gap, not a product defect)  
**Discovered via:** Result 5.2  
**Test status:** PASS (result records "confirmed by the initial session load in section 3.2")

### What was observed

The UAT script for 5.2 Case A prescribes:

1. Navigate to the Pair Coding view with starter code.
2. Do **not** send any messages.
3. Reload the page (F5 / Cmd+R).
4. Verify starter code appears after reload.

The result instead points to the observation from 3.2 (which confirmed starter code appears on *first* load, before any messages). The explicit reload step — confirming the backend re-emits starter code after a reconnect with an empty message history — was not separately run.

### Why this matters

First load and reload-on-reconnect are handled by different code paths. The frontend on first load receives the `exercise_joined` event with starter code embedded. On reconnect, it receives a `history_snapshot` followed by a `code_state` message. It is possible for both to work independently while one path has a subtle bug the other does not.

### Recommended action

If a follow-up UAT pass is run, explicitly execute the Case A steps as written: join a fresh session with starter code, reload immediately without sending any message, and confirm starter code is still present. This is a low-risk gap but worth closing for completeness.

---

## Observation — AI renames function body but not function name (D.1)

**Severity:** Not a product bug  
**Discovered via:** Result D.1

### What was observed

In test D.1, when asked to "modify it to return the cube instead", the AI changed the return expression to `number * number * number` but left the function named `square`. The result notes this in passing.

### Assessment

This is an AI model behaviour issue, not a defect in the application. The code panel correctly updated, the terminal re-ran automatically, and the test passed. No code change is indicated. It may be worth noting as context if prompts for driver mode are ever tuned.

---

## Summary

| Issue | Severity | Action required |
|---|---|---|
| Temp filename `question.py` mismatches UI label `solution.py` | Low-medium | Fix backend to align internal filename with displayed filename |
| 5.2 Case A tested by proxy, not directly | Very low | Re-run with explicit reload step in a follow-up pass |
| AI preserves old function name during refactor | N/A (model behaviour) | Consider in prompt tuning if desired |
