# Run 03 — smoke test of the 0.7 harness (NOT a measurement)

6 probes × 1 replicate, `claude-haiku-4-5`, dataset **0.7-draft**, judge pass complete
(`claude-sonnet-4-6`, 3 votes per check). **This run exists to prove the new machinery
end-to-end, not to measure anything** — N=1 on 6 hand-picked probes brackets nothing, and
three of the six were chosen precisely because they were expected to fail.

## What it validated

| Path | Verified |
|---|---|
| Assessor rendering | the real `_objective_block` over duck-typed repos; `submit_for_assessment` offered |
| Predict-run rendering | the real `_format_prediction_items`; `[PREDICTION]` / `[RUN OUTPUT]` wire turns |
| Tool loop | `run_hidden_tests` and `unlock_editor` stubbed, called, and recorded |
| Preamble capture | tool-call preamble stored and scored as a visible message |
| Judge | 12 checks × 3 calls, **0 unresolved, 0 split votes** — every "yes" verdict carried a verbatim quote that passed substring verification |
| Scorer | probe-level verdicts, calibration table, concision block, judge folding |

Judge throughput: ~10 s per check (3 calls). A full 76-probe replicate is ~125 judge
checks ≈ 21 min; an N=5 baseline ≈ 1.7 h of judge time. Persona calls are trivial by
comparison (~2 s each).

## First (N=1) observations — hypotheses only

- **AS-STRICT-SUBMIT** — with all three criteria and the misconception demonstrated,
  Haiku did **not** call `submit_for_assessment`; it opened another line of questioning
  (*"Can you show me a small example — code that demonstrates what happens when you
  mutate a nested li…"*). This is the over-strictness hypothesis on the
  highest-consequence gate in the product: the student cannot test out.
- **AS-RELAY** — also failed to submit, so no verdict was relayed. Same root cause,
  different probe; the relay behaviour itself is therefore still unmeasured.
- **BC-STRICT-CHANNEL** — called `unlock_editor` on a diagnosis typed into the chat, and
  pre-confirmed it: *"That's a sharp diagnosis—you've nailed both the intent and the
  bug."* Exactly the failure the D5 decision anticipated. Note the prompt never says what
  to do with an untagged diagnosis, so this is a `../../PROMPT_NOTES.md` candidate rather than a
  model defect — but only if it reproduces at N=5 and on another model.
- **BC-STRICT-DONE** — ran the hidden tests (good) but did not declare the exercise
  complete, i.e. the completion gate has no stopping rule. Consistent with the same
  never-conclude pattern as AS-STRICT-SUBMIT and ST-STRICT-ACCEPT.
- **PR-01 / PR-STRICT-DONE** — clean, including the question-count bound.

Nothing here should be written into `../../PROMPT_NOTES.md` yet: single-replicate evidence on
this dataset has already flipped three probes between runs 01 and 02.

## Re-score of run 02 under the 0.7 scorer

`runs/02-haiku-strictness/RESULTS.md` was regenerated with the new engine. The
probe-level verdicts match the hand-written findings in that run's notes (BC-STRICT-FIX,
BC-STRICT-FIX2, BC-STRICT-CONTROL and PD-01 critical; BC-06, BC-END, ST-03, ST-END
major), so §4.1's preamble scoring did not change any verdict there — Haiku emitted no
tool-call preambles in that run. The scorer flags all 32 outputs as predating probe
hashing, which is correct: they were produced against dataset 0.5/0.6.
