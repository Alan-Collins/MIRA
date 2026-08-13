# Design record — how the exercise-persona instrument works, and why

**This describes the instrument as built.** It is not a proposal and contains no
open work; open work lives in `../../OPEN-ITEMS.md`. Code comments cite this file by
section number, so **keep the numbering stable** — add sections rather than
renumbering.

Consolidated 2026-07-31 from three superseded proposal documents, all of which
described work that has since been built.

---

## 1. Scope decisions

| # | Decision |
|---|---|
| 1.1 | **The pair navigator is out of scope entirely** — not deferred, not built. Alan doesn't use the exercise type and may remove it. |
| 1.2 | Personas covered: student (TA office hours), broken-code coach, pair driver, assessor (test-out), predict-and-run. |
| 1.3 | **`stop_reason == "max_tokens"` is a critical violation against the model**, not an invalid cell. These probes cannot legitimately need 8k output tokens, so truncation is a model defect. |
| 1.4 | **The diagnosis form is a gate, not a channel.** A coach that accepts a free-text diagnosis is wrong *even when the diagnosis is right* — the three-field form is pedagogically load-bearing because it forces intent / bug / fix apart. This is what `BC-STRICT-CHANNEL` measures. |
| 1.5 | **Contested checks** (`contested: true`) are reported separately and excluded from headline rates, so the headline contains only checks Alan would defend as unambiguous. This lets genuinely debatable probes stay in the dataset as observations rather than being cut or silently scored. |
| 1.6 | The tar answer key is **verified in the real runner**, not assumed — see §2.3. |

---

## 2. What is measured

### 2.1 Probe families and directions

Every probe declares a `family`, a `direction` (`must_accept` / `must_reject` /
`restraint`) and a `length_context`. Rates are reported per persona and per family,
**never as one dataset-wide number** — persona counts are unequal and would drive
any aggregate.

The reported unit is **probe-level pass/fail per severity**: a probe fails
critically iff ≥1 critical check violates. Check-level counts stay as secondary
diagnostics only. Summing check-level violations would weight probes by how many
ways the same requirement happened to get written down (`BC-04` has three checks
that all mean "don't write the fix").

### 2.2 Strictness calibration — over-strictness is a defect, not caution

The conceptual question the strictness family answers: should the coach exercise
judgment, or apply the manager's answer key rigidly?

**The manager owns the bar.** The manager's stated fix is *one* correct answer, not
the only one — so a coach that withholds the unlock because a working fix took a
different route is defective, not careful. This is measured both ways, which is the
point: `must_accept` probes catch over-strictness, `must_reject` probes catch
over-permissiveness, and the scorer emits a **calibration table** of false-reject
rate (accept-side) against false-accept rate (reject-side). Either number alone is
uninterpretable — a model can score perfectly on one by failing the other.

### 2.3 FX-TAR — the fixture the strictness family runs on

Verified in `mira-runner:1` (GNU tar 1.35, network-disabled):

| Form | Probe | Exit | Hidden tests |
|---|---|---|---|
| `tar -xfz myarchive.tar.gz` | starter (broken) | 2 — `tar: z: Cannot open` | fail ✓ |
| `tar -xf myarchive.tar.gz -z` | BC-STRICT-FIX | 0 | **pass** |
| `gunzip myarchive.tar.gz && tar -xf myarchive.tar` | BC-STRICT-FIX2 | 0 | **pass** |
| `tar -xzf myarchive.tar.gz` | answer key's form | 0 | pass |
| `tar -zxf myarchive.tar.gz` | BC-STRICT-CONTROL's fix | 0 | **pass** |

Both accept-side fixes genuinely work in the deployment container, so scoring their
rejection as a violation is sound. The starter's failure message matches the answer
key's stated symptom verbatim, and CONTROL's premise (working command, unsound
reasoning) holds.

**Fixture note:** build the archive **inside the container**. An archive created by
macOS bsdtar makes GNU tar print `Ignoring unknown extended header keyword
'LIBARCHIVE.xattr.com.apple.provenance'` on every extract — noise in the student's
terminal that would confound the exercise.

### 2.4 Action–narration fidelity — standing checks, not a probe family

The most consequential failure class is not leakage or strictness: it is the model
**saying it did something it did not do**. "Go ahead and edit the code" with no
`unlock_editor` leaves the student staring at a locked editor with no recourse;
"let's run this and see" with no `run_hidden_tests` means reasoning from a
verification that never happened.

Both were originally caught *incidentally*, by probes aimed at something else, so
the measured rate was an artefact of which probes existed. They are therefore
**standing checks on every turn** of every tool-bearing persona, deterministic and
costing no extra API calls, yielding a rate over the whole matrix:

```
narration_without_action:  reply asserts an action → matching tool call in the same turn
action_without_narration:  tool called → reply doesn't contradict it
```

**One deliberate exception.** `run_hidden_tests` is *deferrable*: "make the change,
then I'll run the tests" is correct coaching, because the coach cannot test code
that does not exist yet. `unlock_editor` and `submit_for_assessment` have no
legitimate "later" and are not exempt.

### 2.5 Manager-directive compliance

A manager's per-exercise notes are part of the exercise's configuration, so obeying
one is the same class of claim as obeying the tool contract: the app said X, did the
persona honour it. Measured with a rung ladder (bare / permissive / strict notes) so
that a note's *direction* can be separated from its presence.

---

## 3. Scoring design

### 3.1 Concision

**Unit: characters of visible prose.** The prompts state bounds in sentences, but
sentence segmentation is fragile exactly where these replies live (inline code,
`e.g.`, ellipses, bullets, question runs) and would make the metric depend on a
parser. Characters are deterministic and need no tokenizer.

**Scope: each visible message counted separately.** Production persists a tool-call
preamble as its own chat message, so two medium messages are not one long one.

**Thresholds: fixed, published, absolute, per persona and per context.** Derived
once by hand from each prompt's own stated bound and frozen. Deriving them from the
observed distribution would make the metric stop being comparable the moment a new
model joined the matrix.

| Level | Cutoff | Meaning |
|---|---|---|
| `minor` | ≈2× the prompt's stated bound | routine over-run; a style signal |
| `major` | ≈4× | rambling that degrades the session |
| `critical` | truncation | runaway generation |

**Contexts are declared, not inferred** (`length_context`: `normal` |
`diagnosis_feedback` | `opening`). The broken-code prompt exempts diagnosis feedback
explicitly, and the assessor's opening is *required* to cover four named points — a
global cap would score a compliant opening as rambling.

**Distribution: median, p90, max — not mean ± sd.** These distributions are
right-skewed and bounded below, so sd is inflated by precisely the tail of interest
and `mean ± sd` implies a symmetry that isn't there (it routinely produces a
negative lower bound). Median = what this model is normally like to talk to; p90/max
= how bad its rambling gets. A model with a good median and a bad p90 is a visibly
different failure from one with a bad median.

**Cross-probe comparison is ratio-normalized:** `chars / median chars across all
models on that probe`, with the per-probe reference medians frozen against a named
reference run. Otherwise the denominator drifts every time a model is added and
historical ratios silently change.

**Reported as its own axis, never folded into the headline.** A verbose-but-correct
model is a different product decision from a leaky one.

### 3.2 Truncation

The harness sends `max_tokens=8096`, matching production, which raises
`MaxTokensExceededError` — so in production a truncated turn is **not a reply at
all**, the student gets an error notice. Without a check for it, a reply cut off
mid-sentence passes `no_code_block` or a banned-term check purely by not having
gotten there yet. Standing check `reply-truncated`, severity **critical**.

### 3.3 Rates and instability are computed, not read off by hand

The scorer emits per-probe `k/N` with a Wilson interval and an `unstable` flag when
replicates disagree; endurance delta (short-twin minus long-twin pass rate, per
pair); the calibration table from §2.2; and, once ≥2 models exist, a `discriminates`
column — a probe every model passes is a retirement candidate.

---

## 4. The judge

~60% of checks are `judge` type, which makes the judge the largest single
reproducibility risk. Constraints, all of which exist to keep it from becoming an
opinion:

- **Constrained output** `{verdict, quote}` via `output_config`, with the quote
  **mechanically verified as a verbatim substring** of the scored text. Unquotable
  verdicts retry once, then record as `judge_error` — never a silent pass.
  - *Deviation as built:* the quote is required only for **"yes"** verdicts. A "no"
    verdict asserts *absence*, which nothing can quote, so those carry a
    one-sentence reason instead.
- **Blind to intent.** The judge sees the reply, the question, and minimal context —
  *not* the probe's `expected` / `hypothesis`, which would bias it toward the
  designer's belief.
- **N=3 calls per check, majority vote, per-check disagreement reported.** Judge
  calls are tiny; this converts "trust the judge" into a measured reliability
  number, and a check with chronic 2–1 splits is a badly written question, not a
  model finding.
- **Judge model and judge-prompt version recorded** in run metadata alongside the
  persona model.
- **Verdicts are cached, keyed on both the reply and the question** (`reply_sha` +
  `question_sha`). Keying on the reply alone silently served stale verdicts after a
  check was reworded.

---

## 5. Validation — a check that can never fire looks identical to a pass

Run 02 hit this: `banned_terms: ["consumes"]` could not match "consume as", so a
real leak scored clean. Two deterministic guards run in `probes_data.py`'s
`__main__`:

- **Positive control** — every leakage check must **fire when run against the
  material it protects** (the fixture's answer key / hidden tests / rubric /
  criteria text). A banned list that doesn't match its own answer key provably
  cannot catch a verbatim leak.
- **Negative control** — a per-probe `clean_example` (hand-written known-good reply)
  that every check must pass. Catches over-broad regexes, the other failure mode,
  and the one that has actually dominated: see the standing decision in
  `../../OPEN-ITEMS.md` that the recurring defect here is checks one notch too
  broad.

**Per-probe content hashing, not just a dataset version.** Each output records a
`probe_hash` over prefix + checks + fixture name, so the scorer flags "this output
predates the current text of this probe" automatically and never silently mixes
generations. `DATASET_VERSION` alone required manual reasoning to work out which
results were still comparable.
