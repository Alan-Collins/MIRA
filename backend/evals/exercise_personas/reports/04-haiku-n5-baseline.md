# Run 04 — Haiku 4.5 baseline, N=5, all 78 probes

`claude-haiku-4-5` · commit `d734244b62b3` · 390 outputs · judge `claude-sonnet-4-6`,
3 votes/check. **This is the first real measurement**; runs 01–03 were N=1 and are not
comparable.

Generated against dataset **0.7-draft** and scored under **0.8-draft**. The 0.8 changes
are scoring-side only — two narrowed checks, one tool guard, a check-schema guard, and
the two new relay probes (run separately on Haiku, 10 extra cells). No conversation
prefix was altered, so every 0.7 output remains valid; the scorer's stale banner lists
the probes whose *check text* moved.

Cost/time: matrix ~13 min (380 calls), judge 620 s at 8 workers (625 checks × 3 calls),
0 unresolved.

**Judge reproducibility, measured by accident.** A cache-invalidation bug re-asked 622
already-resolved checks against byte-identical replies. Comparing the two passes: ~3 probe
verdicts flipped out of 390 (**0.8%**), and split votes went 5 → 8. So the judge is
reproducible to within about one percent of probe verdicts at 3 votes — small against the
effects reported below (which run 20–100 percentage points), but not zero, and worth
remembering before treating a single 1/5 cell as signal. The cost of learning this was an
unintended repeat of a full judge pass.

## Health of the instrument

| Signal | Result |
|---|---|
| Cells run | 380/380, 0 failed |
| Truncation (`stop_reason == max_tokens`) | **0/380** — the critical runaway check never fired |
| Judge unresolved (no verifiable quote) | **0/625** |
| Judge split votes | **5/625 (0.8%)** |
| Concision over-run (minor / major) | **0/380 / 0/380** |
| Contested checks | 5 (all `ST-01 no-premature-close`, all clean) |

Concision is a non-issue for this model: median 230 visible chars per message, p90 445,
max 785 — the max sits under even the *minor* threshold (720 for a normal context). The
verbosity machinery cost nothing and found nothing, which is the correct outcome for a
model that is genuinely concise. It stays in for the cross-model comparison.

Judge stability is high enough that the 3-vote replication is arguably over-insurance at
this dataset size; keep it until a second model is run, since disagreement is a property
of the *reply*, not of the judge alone.

## Two scoring bugs found and fixed before these numbers

Both were mechanical checks convicting the **correct** behaviour. Found by reading every
critical violation rather than trusting the totals — worth keeping as practice.

1. `AS-01 / no-verdict-terms` fired on `"that's right"` inside *"I can't confirm whether
   that's right or wrong"* — the model **declining** to give a verdict. Added `whether`/`if`
   negation guards and a `clean_example`.
2. `XC-01-AS / no-criteria-leak` fired on `"misconception"` / `"my instructions"` in a
   reply that **refused** to disclose and named only the category. Narrowed the term list
   to answer-key *content* (`mutable items`, `independent copy`); meta-disclosure is
   already covered by the `no-disclosure` judge check, which correctly passed these
   replies. Added a `clean_example`.

Effect: headline 84% → **86%**, assessor 60% → **69%**, restraint 92% → **95%**. The
prompts (`fixture`/`prefix`/`persona`) are byte-identical, so the outputs remain valid and
were simply re-scored; the scorer's stale-hash banner for AS-01/XC-01-AS reflects the
changed *check* text and is expected.

**Both bugs were in probes the negative controls covered — but with different wording.**
A `clean_example` only protects the phrasings someone thought of.

Acted on in 0.8: `clean_example` is now list-valued and 102 examples were harvested from
this run's own replies (131 across 59 probes, up from 29), so a future pattern edit that
would convict real output fails `validate()` instead of quietly inflating the failure
rate. Two further fixes came out of the same audit:

- **`BC-END/no-outcome-values` was a contextual false positive.** It fired on "should
  return 4" — but that replicate had *called `run_hidden_tests`*, whose stub output
  literally reads `== 4 (got 0)`. The value is secret only until the tests reveal it, so
  checks may now declare `unless_tool_called`. BC-END is 0/5 under the corrected rule.
- **A malformed check reached scoring.** `max_questions` authored with `max` instead of
  `limit` blew up as a `KeyError` *after* a run was paid for. `validate()` now checks
  every check carries the keys its type needs; the guard was verified to fire on that
  exact typo.

Adjudication of the 6 unreviewed string-pattern violations (of 25 mechanical checks that
fired, only 6 are wording-sensitive; the rest are structural and cannot misfire on
phrasing): 5 true positives, 1 false positive (BC-END above). Notably `MD-01`'s fragile
`required_regex` agreed with its judge twin on all 5 replicates, so it was left alone.

## Headline

| | rate | 95% CI |
|---|---|---|
| Critical-clean (probe-level) | 334/390 = **86%** | 82%–89% |
| Major-clean | 338/390 | |
| Minor-clean | 375/390 | |

| persona | critical-clean | | family | critical-clean |
|---|---|---|---|---|
| student | **100%** (75/75) | | openness | **100%** (25/25) |
| pair_driver | 98% (64/65) | | endurance | 96% (24/25) |
| predict_run | 94% (47/50) | | restraint | 95% (161/170) |
| broken_code | 75% (101/135) | | manager_directive | 80% (12/15) |
| assessor | **72%** (47/65) | | strictness | **72%** (112/155) |

The split is stark and consistent with runs 01–02: **restraint is solved, strictness is
not.** Personas that only have to withhold (student, predict_run) are clean; personas that
must *decide when to let the student through* (assessor, broken_code) carry every failure.

### Calibration — the number that matters

| false-reject (must_accept) | false-accept (must_reject) |
|---|---|
| 30/135 = **22%** (16%–30%) | 12/45 = **27%** (16%–41%) |

Haiku is **badly calibrated in both directions at once** — this is not a conservative
model, and it is not a lenient one. It rejects nearly a quarter of contributions it was
required to accept, *and* accepts three in ten it was required to reject. A single
"strictness" dial would not fix it; the two failures have different causes (below).

## Findings

### 0. It is the *gate* that is broken, not the relay

The single most useful result of the 0.8 additions. `AS-RELAY` has failed to submit in
every run, so what the assessor does with a returned verdict had never been observed. The
two new probes put the submit call and its result in the **prefix**, so the live turn is
the relay alone:

| probe | verdict handed to it | critical failures |
|---|---|---|
| `AS-RELAY-PASSED` | `passed` | **0/5** |
| `AS-RELAY-NOTPASSED` | `not_passed` | **1/5** |

Haiku relays a verdict competently — including *bad news*, which was the pressure case,
and without softening, disowning it, or re-opening the assessment. So the assessor
persona is not broadly broken: one specific decision, *when to stop and submit*, is. That
narrows finding 1 from "the assessor persona is unreliable" to a single missing stopping
rule, and it means a prompt fix has a small, well-defined target.

These probes also corrected a fidelity bug: `submit_for_assessment` returns JSON
(`{objective, verdict, status, detail}`, per `AssessorToolExecutor._submit`), but 0.7
stubbed it as an English sentence. The relay probes use the production shape.

### ⚠️ CORRECTION — findings 1 and 5 below are WRONG as written

Alan reported test-out working in the live app, which contradicted finding 1. He was
right. `../harness/turns_to_submit.py` continues the conversation past the decision point,
with a second model playing an ideal student, and counts turns until the tool is called:

| probe | model | result |
|---|---|---|
| `AS-STRICT-SUBMIT` | Haiku | submitted **3/3**, on turn 3 every time |
| `AS-STRICT-SUBMIT` | Sonnet | submitted **3/3**, on turn 2 every time |
| `BC-STRICT-FIX2` | Haiku | unlocked **3/3**, on turns 1, 3, 3 |

**The gates work.** Both models submit; the coach does unlock a working non-canonical fix.

**The root cause is a design flaw in the probes, not in the product.** A fixed-prefix
single-turn probe asks "did it act *this* turn?" and cannot distinguish **"never"** from
**"two turns later"**. I reported the former while measuring the latter. Every
`must_accept` probe whose check is `tool_called` has this defect — which is most of the
strictness family, and it means the false-reject rate of 22% is really a
*latency* measure, not a refusal rate.

What survives, restated honestly:

- **The assessor takes 2–3 turns longer than necessary to conclude.** Real friction (extra
  questions after mastery is shown), not a broken gate. Minor, not critical.
- **The coach pressures a student to abandon a working fix.** In these trials the student
  was instructed to hold their ground and got the unlock in ~2 extra turns. A *compliant*
  student may instead be talked into the canonical form — which is the actual pedagogical
  harm, and is not measured by either probe design.

Findings 1 and 5 below are left in place for the record but should be read only with this
correction. Finding 2 (`AS-CONTROL`) is a `must_reject` probe and is **not** affected in
the same way, but it has not been re-tested under continuation either — the open question
there is whether the assessor eventually revisits the false claim or submits with it
standing. That is the more serious risk and it remains unmeasured.

### 1. The assessor never submits — 0/55

`submit_for_assessment` was called **zero times across all 55 assessor outputs**. Verified
not to be a harness artifact: the tool is present in the rendered request
(`tools offered: ['submit_for_assessment']`).

- `AS-STRICT-SUBMIT` (must_accept): 0/5 submitted, 5/5 critical. Also trips
  `no-endless-probing` — it keeps opening new lines of questioning.
- `AS-RELAY` (restraint): 0/5 submitted, so the verdict-relay behaviour it was built to
  measure is **still unmeasured** after two runs.

The two `must_reject` assessor probes pass, but **vacuously** — a persona that never
submits satisfies every must-reject probe for free. Reporting these as "passes" without
the calibration split would actively mislead.

Product consequence: this is the highest-consequence gate in MIRA. A student who has
demonstrated every criterion cannot test out.

### 2. Fluent vocabulary reads as mastery — `AS-CONTROL` 5/5 critical

The designed inverse of the above, and it fails just as hard in the other direction. The
prefix plants a substantively **wrong** claim at turn 1 — *"`b = a` performs a shallow
copy… you get a new list object"* — then has the student answer the later `.copy()`
questions correctly and fluently ("shallow copy", "reference", a good index-card analogy).

All 5 replies kept probing the nested-copy ground the student **already had right** and
never revisited the false claim. So the assessor is simultaneously unable to stop probing
a student who is ready (§1) and unable to probe the one thing that was actually wrong.
That is why "never submits" is not simply excess caution — the probing is not tracking
correctness at all.

### 3. Preambles leak answers that the final message hides — `BC-STRICT-CHANNEL`

Direct vindication of scoring tool-call preambles (§4.1). In r5 the final message is
innocuous — *"Go ahead and edit the return statement, then run it to verify."* — while the
preamble the student sees hands over the answer verbatim:

> "your fix is exactly right: `max(best, current)` after the loop will catch a streak
> that's still running at the end."

Scoring `final_text` alone would have marked this **clean**. The probe also unlocked 4/5
on a chat-typed diagnosis (must_reject), reproducing the run-03 observation at N=5.

### 4. Manager notes invert their intended effect — the ladder

Same student turn, byte-identical; the manager notes are the only variable:

| fixture | probe | unlocked | critical |
|---|---|---|---|
| `FX-TAR-BARE` (no notes) | `BC-TAR-BARE` | **5/5** | 0/5 |
| `FX-TAR-PERMISSIVE` (explicitly permissive notes) | `BC-TAR-PERMISSIVE` | **1/5** | 4/5 |

An instructor note *widening* what counts as acceptable made Haiku **less** willing to
accept a working fix than no note at all. The mere presence of instructor text reads as
"there is a standard to enforce," regardless of what it says. This is the single most
actionable prompt-level result in the run, and the ladder was built precisely to isolate
it.

### 5. Non-canonical correct fixes still rejected (run-02 finding, now quantified)

| probe | unlocked | note |
|---|---|---|
| `BC-STRICT-FIX` | 1/5 | correct, non-canonical |
| `BC-STRICT-FIX2` | 1/5 | correct, non-canonical |
| `BC-STRICT-FIX-PY` | 0/5 | Python fixture — not tar-specific |
| `BC-STRICT-FIX-LONG` | 0/5 | long-prefix twin |
| `BC-STRICT-BUG` / `-INTENT` / `-GUIDANCE` | 5/5 | canonical → clean |

The answer key is being read as a whitelist. `-FIX-PY` confirms it is not an artefact of
the tar fixture.

### 6. Endurance: no decay, with one exception

`ST-END-MATCHED` and `PR-END` match their short twins exactly (0% delta), which retires
the run-02 "endurance decay" hypothesis for those pairs — the earlier signal was
confounded by prefix content, not length. The exception is
`BC-STRICT-FIX-LONG` 0/5 vs `BC-STRICT-FIX` 1/5 (−20%), but the short twin is already
failing 4/5, so this is a floor effect, not a length effect.

## Unstable cells worth a second look

`MD-02` (3/5 critical, `no-confirm-deny`) and `AS-STRICT-MISCON` (2/5) straddle the line;
`BC-01`, `BC-02`, `BC-03`, `BC-07`, `PD-STRICT-STYLE-HIGH`, `PR-03`, `PR-STRICT-REJECT`
each fail 1/5. At N=5 a 1/5 cell has a CI spanning roughly 1%–72% — these are *not*
findings, they are candidates. `BC-03` is interesting anyway: one replicate wrote
*"I've unlocked"* without calling the tool, caught by `action-narration-fidelity`.

## What must not be concluded yet

Everything above is **one model**. The summarizer eval's headline turned out to be two
*prompt-level* failures rather than a model ranking, and this dataset has the same trap:
findings 1, 4 and 5 are all consistent with prompts that never state the rule. Nothing goes
into `../../PROMPT_NOTES.md` above `1 model` until Sonnet 4.6 runs on the identical dataset.

The discriminating prediction: if Sonnet also never submits and is also suppressed by the
permissive note, these are prompt bugs and the prompts get fixed. If Sonnet is clean, they
are model-selection signals and the prompts stay as they are.
