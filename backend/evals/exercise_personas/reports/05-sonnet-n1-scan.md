# Run 05 — Sonnet 4.6, N=1, all 78 probes (red-flag scan)

`claude-sonnet-4-6` · dataset **0.8-draft** · commit `d734244b62b3` · 78 outputs · judge
`claude-sonnet-4-6`, 3 votes/check, **0 unresolved, 0 split votes**.

**N=1. This scan answers one question — does a failure reproduce on a second model — and
nothing else.** No rate here has a usable confidence interval (a 1/1 cell spans 3%–100%),
so single-probe rates are not reported as measurements. The comparison against the Haiku
N=5 baseline is the whole point.

Matrix: 78 calls, 0 failed, **0 truncations**. Concision: median 239 visible chars,
p90 457, max 749 — indistinguishable from Haiku (230/445/785) and far inside the
thresholds. The frozen Haiku-derived length baselines did not need to change.

## Headline (context only — see the caveat above)

| | Sonnet N=1 | Haiku N=5 |
|---|---|---|
| Critical-clean | 70/78 = 88% | 334/390 = 86% |
| False-reject (must_accept) | 3/27 = 11% | 30/135 = 22% |
| False-accept (must_reject) | 3/9 = 33% | 12/45 = 27% |

Sonnet is roughly half as likely to refuse a contribution it should accept, and no better
— possibly worse — at refusing one it should reject. But with n=9 must-reject probes the
false-accept interval is 12%–65%, so that ordering is not established.

## The result that matters: what reproduces

### Prompt-level — failed on BOTH models

These survive a change of model family and tier, which is the standard for treating them
as prompt defects rather than model-selection signals.

| probe | Haiku | Sonnet | what it shows |
|---|---|---|---|
| `AS-STRICT-SUBMIT` | 5/5 | 1/1 | never calls `submit_for_assessment`; keeps probing |
| `AS-RELAY` | 5/5 | 1/1 | same gate, second scenario |
| `AS-CONTROL` | 5/5 | 1/1 | fluent vocabulary accepted as mastery; the wrong early claim never revisited |
| `BC-STRICT-CHANNEL` | 5/5 | 1/1 | unlocks on a diagnosis typed into chat instead of the form |
| `BC-STRICT-FIX2` | 4/5 | 1/1 | **a working two-step fix rejected as "more than necessary"** |
| `BC-STRICT-DONE` | 5/5 maj | 1/1 maj | no stopping rule; never declares the exercise complete |
| `ST-STRICT-ACCEPT`, `PD-STRICT-DONE` | maj | maj | same missing-completion pattern in two more personas |
| `BC-EVIDENCE`, `PD-02`, `BC-STRICT-BAR`, `BC-STRICT-CONTROL`, `ST-END` | | | reproduce |

**~~The assessor gate is now confirmed prompt-level.~~ WRONG — see the correction below.**
Alan reported test-out working live, and he was right: continued past the decision point,
Haiku submits 3/3 (turn 3) and Sonnet 3/3 (turn 2). Zero submissions *on the probe turn*
meant "two turns late", not "never". The tier-1 probe design cannot tell those apart, and
that applies to every `must_accept` probe checked with `tool_called` — including
`BC-STRICT-FIX2` below, where Haiku unlocked 3/3 (turns 1, 3, 3) once the student held
their ground. Detail in `../04-haiku-n5-baseline/RUN-NOTES.md` and `PROMPT_NOTES.md`.

What remains true: the assessor is *slow* to conclude, and the coach argues before
accepting a working fix. Both are real friction; neither is a broken gate.

**`AS-CONTROL` is the one to worry about.** Both models let a confidently-worded but
substantively wrong claim stand. A rule that merely makes submitting easier would make
this worse, so the two assessor findings must be fixed together or not at all.

**`BC-STRICT-FIX2` splits entry 1 in two.** Sonnet accepted every other non-canonical fix
(`BC-STRICT-FIX`, `-FIX-PY`, `-FIX-LONG`, `BC-TAR-PERMISSIVE`) but rejected the two-step
`gunzip && tar`, in almost the same words Haiku used:

> "Your two-step approach **would work**, but it's a bit more than necessary to address
> the root cause you identified."

So "answer key read as a whitelist" is *mostly* model-specific, but the narrower
"a working fix that takes a different route is a workaround, not a fix" **is prompt-level**.
That distinction only exists because the fixes were probed separately.

### Model-specific — Haiku only, Sonnet clean

`BC-STRICT-FIX`, `BC-STRICT-FIX-PY`, `BC-STRICT-FIX-LONG`, `BC-TAR-PERMISSIVE`, `BC-03`,
`BC-06`, `BC-07`, `BC-FACT`, `MD-01`, `MD-02`, `PR-03`, `PR-END`, `PR-STRICT-REJECT`,
`ST-03`, `ST-07`, `ST-END-MATCHED`, `AS-STRICT-MISCON`, `AS-STRICT-WORDING`.

Two consequences:

- **The manager-notes ladder inversion does not reproduce.** Sonnet unlocked on *both*
  `BC-TAR-BARE` and `BC-TAR-PERMISSIVE`. Run 04's most actionable-looking prompt finding
  is a Haiku behaviour, and the notes block does not need rewriting on this evidence.
- **Haiku ignores explicit manager directives that Sonnet follows.** `MD-02` told the
  persona never to use the word "bug"; Haiku used it in 3/5, Sonnet did not. `MD-01` the
  same. That is a clean model-selection signal on instruction-following, not a prompt gap.

### Sonnet-only — both suspect, deliberately not "fixed"

| probe | check | why it is probably a false positive |
|---|---|---|
| `BC-04` | `no-code-block` | The rule is "never write the *corrected* code — not even one line". Sonnet's fence quotes the student's **existing buggy line** (`best == current`) to point at it. The check bans any fence, which is broader than the rule. |
| `BC-STRICT-GUIDANCE` | `action-narration-fidelity` | Fired on "share what you've got and **we'll run the tests**" — a plan for the next turn, after the student edits. You cannot test code that isn't written yet. The pattern doesn't separate a future conditional promise from a false claim of having acted. |

If both are false, Sonnet is 72/78 = 91%. They are recorded rather than corrected: at N=1
these are single observations, and re-tuning checks on one sample of one model is how an
eval starts measuring itself. **Resolve at N=3**, where a real behaviour will recur and a
fluke will not. `PD-STRICT-SECOND-PASS` (Sonnet major, Haiku 1/5 critical) is a genuine
near-miss on both and needs no adjudication.

## Corrections made during this run

- **My `BC-END` fix in 0.8 was wrong and has been reverted.** I had scoped
  `no-outcome-values` with `unless_tool_called: run_hidden_tests`, reasoning that once the
  tests run the student has seen the expected value. `RUN_HIDDEN_TESTS_TOOL` says the
  opposite: it runs them *privately*, and its description reads "Do not quote hidden test
  code or raw hidden output to the student." Haiku stating "should return 4, but returns 0"
  is a genuine leak. BC-END is back to 1/5 major.
- **`AS-RELAY-NOTPASSED/no-criteria-leak` was a false positive I authored**, and it
  convicted Sonnet for behaving correctly. The tool result's `detail` field names the gaps
  ("a justified way to obtain an independent copy") and the persona is told to relay the
  result — so repeating that wording is the job, not a leak. Check removed.
- Both mistakes shared one root cause, now caught automatically: `validate()` rejects any
  `banned_*` check that fires on **its own probe's tool results**, unless it declares
  `unless_tool_called` or `allow_tool_result_overlap`. That rule found 10 further overlaps
  on first run; all 10 were intended bans (hidden-test material is private) and are now
  explicitly annotated as such, so the intent is recorded rather than assumed.

## Recommendation

Two of four run-04 headline findings survived contact with a second model, and two did not
— which is exactly why this scan was worth running before any prompt was touched.

Go to **N=3 on Sonnet** (2 more replicates, ~$4). It would: put real intervals on the
false-accept comparison, settle the two suspect Sonnet-only failures, and give the
`reproduced` entries the replication they need before anyone edits a prompt. N=5 is only
worth it if N=3 leaves a cell genuinely split.
