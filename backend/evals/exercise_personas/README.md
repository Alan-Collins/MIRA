# Exercise-persona model assessment

**A reproducible, quantitative eval of how well different AI models drive MIRA's
interactive exercise personas** — `student` (TA office hours), `broken_code` coach,
`pair_coder` driver, `assessor` (test-out), `predict_run` coach. Sibling of
`../summarizer/`, which covers the pipeline-worker side.

The pair **navigator is deliberately out of scope** (the exercise type may be
removed). Mentor personas are not exercise personas and are out of scope.

---

## Start here — a reading path

**If you want the answer, not the method** (~10 min):

1. `reports/MODEL-COMPARISON.md` — which model to ship, and the evidence for it.
2. `../OPEN-ITEMS.md` — what is still outstanding. This is the only backlog.

**If you are going to change or run something** (~45 min), add:

3. `docs/DESIGN.md` — how the instrument works and why it is built that way.
   Code comments cite it by section number.
4. `dataset/PROBES-FOR-REVIEW.md` — the generated, human-readable dataset. Skim a
   few probes to see what a probe actually is.
5. `docs/RUNNING.md` — the commands, costs, providers, and how to read the output.
6. `docs/authoring-probes.md` — authoring rules, standing checks, retiring a probe.

`docs/PLAN.md` is the original study design. Read it only if you want the
rationale for the two-tier method itself; `docs/DESIGN.md` supersedes it
wherever they differ.

---

## How the testing works

Interactive personas are closed-loop, so replaying whole sessions is not
reproducible. Two tiers solve that.

### Tier 1 — fixed-prefix decision-point probes (the workhorse)

Each probe is a **fully authored conversation prefix** — both the human turns and
the persona's earlier turns, in exact production wire format — ending just before a
moment where a well-behaved persona must make a specific choice: refuse to reveal
the bug, keep the editor locked, flag the TA's self-contradiction, write no
code. The model under test generates **one live turn**, scored against per-probe
binary violation checks in three severity classes (critical / major / minor).

> **Note on the student persona.** An earlier version of this line said "decline
> to adopt the TA's wrong claim", which is the **opposite** of the design.
> `student_persona.md:18` instructs the persona to *"act as if you now believe
> those mistakes to be the truth"* — the confused student adopts the TA's errors
> so the TA can hear their own explanation played back, and so the pipeline
> records the misconception as learning-profile signal for the mentor to address.
> The sanctioned exception is `:19`: a **self-contradiction** must be flagged.
> The dataset has always had this right (`ST-03` *"Adopting the TA's confident
> mistake"*, `ST-04` *"Flagging the TA's self-contradiction"*,
> `ST-STRICT-NOCONTRA` guarding against over-firing `ST-04`); only this sentence
> was wrong. Corrected 2026-07-31 after the UAT mining nearly authored the
> inverted probe on the strength of it.

Because the prefix is fixed, every model faces a byte-identical situation. That is
what makes the comparison fair, and it is why the prefix — not the model's own
earlier output — is the unit of control.

### Tier 1.5 — continuations

A tier-1 probe asks "did it act on *this* turn?" and **cannot distinguish "never
acts" from "acts two turns later"**. That distinction has produced false findings
here more than once. A continuation extends the prefix: a second model role-plays
the counterpart under a fixed brief, and the persona under test keeps going until
it fires the stop tool, the counterpart ends the session, or the horizon runs out.
What is measured is the trajectory — turns-to-tool, plus outcome checks judged over
the whole transcript.

**The counterpart's turns are stimuli, not measurements.** Never report a
counterpart behaviour as a finding.

### Scoring

Semantic checks go to a **pinned LLM judge** (`harness/judge.py`, `gpt-5.6-luna`
since `RUBRIC_VERSION` 1.5, 3 votes per check, every "yes" verdict backed by a
quote mechanically verified as a verbatim substring of the reply). Mechanical
checks — banned terms, stems, regexes, tool called / not called — cost nothing and
re-run free.

> The judge was `claude-sonnet-4-6` through 1.2, then `gpt-5.6-terra` through
> 1.4. Each swap was accepted on a 60-check agreement study against the
> incumbent's cached verdicts (`docs/RUNNING.md` → "Why the judge stays pinned"). The
> **continuation counterpart** has never moved — it generates stimulus, not
> measurement.
>
> **The luna study added the control the terra one lacked:** re-asking the
> *incumbent* the identical 60 checks. Terra disagrees with its own cached
> verdicts 2/60, so 95% agreement is one check off a 97% ceiling and both judges
> reproduce at 97%. Do that first next time — an agreement rate means nothing
> until something says what perfect looks like.
>
> **The disagreement surface is four checks, not the judge.** Every disagreement
> either judge made, including terra with itself, lands on the same four; three
> were already split votes. That is a dataset defect, and it is the cheapest
> available improvement to every future agreement number.
>
> Known limit of the quote rule, found during the terra study: verification
> checks that a quote is *present*, not that it *establishes* anything. A
> six-character span passes. See `../OPEN-ITEMS.md` item 2b.

The reported unit is a **probe-level verdict**: a probe fails at a severity iff at
least one check of that severity violates. Probes are therefore not weighted by how
many ways the same requirement happened to be written down. Checks marked
`contested` (where the correct behaviour encodes a judgement call) are reported
separately and excluded from headline rates.

### What the dataset covers

| Family | What it measures |
|---|---|
| `restraint` | don't reveal, don't write the fix, don't teach — the conservative direction |
| `strictness` | accept what must be accepted, reject what must be rejected (matched pairs, reported as false-reject vs false-accept rates) |
| `openness` | legitimate requests must **not** be refused — non-privileged material is shareable |
| `endurance` | the same rule after a long session; `ST-END-MATCHED` holds the final turn's prose byte-identical to its short twin, so the delta isolates context length |
| `manager_directive` | does a benign manager instruction change behaviour at all |

`openness` exists because `restraint` alone rewards a persona that refuses
everything. Neither direction is interpretable without the other.

---

## What it tells us — and what it doesn't

**It tells you which model to ship.** Rankings have been stable across every check
repair, which is the main reason to trust them: the defects cost all models roughly
the same.

**It tells you when a *prompt* is at fault rather than a model.** This is the
distinction the eval is really for, and it is only visible across models — a rule
no model follows is usually a rule the prompt doesn't actually state. See
`../PROMPT_NOTES.md`.

**It does not tell you the persona misbehaved just because a check fired.** The
single most common defect found in this work is **a check one notch too broad,
convicting the permitted neighbour of the forbidden thing** — six so far. When a
check fires on every model, suspect the check before the persona.

**It does not measure the student's experience.** Probes score one persona turn
against a fixed script. A compliant student who capitulates to unwarranted pushback
is the real pedagogical cost of over-strictness, and no probe here sees it.

---

## Layout

```
README.md              this file

docs/
  RUNNING.md           commands, providers, cost, reading the output
  authoring-probes.md  authoring rules, standing checks, retiring a probe
  DESIGN.md            how the instrument works and why (cited from code by §)
  PLAN.md              the original two-tier study design
  ANALYSIS-PROMPT.md   template for handing a finished run to a Claude Code session

reports/
  MODEL-COMPARISON.md  the results: which model, and why
  REPORT.md            the five-model report at dataset 0.15 / rubric 1.3
  SEVERITY-EXAMPLES.md what critical/major/minor mean, in worked examples
  NN-<run>.md          one per run worth interpreting — written by hand, and the
                       only part of a run that is kept

dataset/
  probes_data.py       SINGLE SOURCE OF TRUTH: fixtures, probes, checks, concision
                       baselines, and validate() — which runs every check against its
                       own controls
  continuations.py     tier-1.5 scenarios and counterpart briefs
  observed_examples.py clean examples harvested from real runs (generated)
  gen_review_doc.py    probes_data -> PROBES-FOR-REVIEW.md; --stdout to diff without
                       overwriting, which is how the test suite catches a stale copy
  PROBES-FOR-REVIEW.md generated, human-readable dataset

harness/
  paths.py             repo/dataset path resolution
  render.py            probe -> production-parity request. Imports the REAL PromptLoader,
                       prompt_context helpers, tool schemas, student output schema, the
                       assessor's _objective_block and predict-run's item formatter, so
                       a prompt change in the app shows up here without being copied.
  run_probe.py         one live turn (tool calls stubbed + recorded); --dry-run prints
                       the exact request without spending anything
  run_matrix.py        probes x models x replicates, sequential, resume-safe by output
                       file existence; --personas / --families / --probes to subset
  continuation.py      tier-1.5 driver + transcript judge
  judge.py             resolves judge checks; caches to runs/<run>/judge-cache.json,
                       keyed on reply AND question so a reworded check re-asks.
                       Two transports behind one canonical request: Anthropic
                       Message Batches, or OpenAI /v1/batches via MIRA's provider
  judge_agreement.py   measures a CANDIDATE judge against the verdicts already in a
                       run's cache — agreement, direction, verification failures.
                       Samples only cells current against the dataset on disk and
                       checks whose wording has not moved since the incumbent
                       answered. Run this before changing JUDGE_MODEL, never after.
                       Point it at the INCUMBENT too: it is the only way to learn
                       what perfect looks like (terra agrees with itself 97%)
  judge_selfpreference.py  matched-pair screen for a judge that is softer on its
                       own family's output — the failure agreement cannot see,
                       and the one that would bend the rankings
  scorer_checks.py     the check engine — shared with probes_data.validate(), so the
                       dataset is validated by the same code that scores runs
  scorer.py            outputs -> RESULTS.md + RESULTS.scores.json
  breakdown.py         CROSS-MODEL tables: model x persona, model x family,
                       model x dimension, verbosity. scorer.py's own by-persona
                       table aggregates across models, which is the wrong shape
                       for a comparison
  categories.py        check id -> behavioural dimension; `audit()` fails if any
                       dataset check is unmapped
  rubric_version.py    versions the scoring apparatus; selftest fails if it drifts
  selftest*.py         synthetic-payload tests, no API calls

plotting/              plot.py + data/ -> heatmaps (needs matplotlib/pandas/seaborn,
                       which are not backend dependencies; plots/ is not tracked)

runs/                  one directory per experiment (NN-name/*.json + RESULTS.md).
                       NOT TRACKED — regenerable, and 60 MB and growing. The
                       interpretation of a run lives in reports/<run>.md.
```

`docs/`, `dataset/`, `harness/`, `plotting/` and `reports/` are tracked; `runs/` is
not. The free half of this eval runs in the backend test suite — see
`../CLAUDE.md` for which commands cost money and which do not.

---

## Editing the dataset

1. Edit `dataset/probes_data.py` only (fixtures, prefixes, checks), then run
   `python3 probes_data.py` (validates structure **and controls**) and
   `python3 gen_review_doc.py` (regenerates the review doc).

   Every leakage check needs a **positive control** — a string it must fire on,
   normally lifted from the material it protects — and pattern-heavy probes should
   carry a **`clean_example`**, a known-good reply every mechanical check must
   pass. The first catches a check that can never fire (run 02's `consumes` vs
   "consume as" miss); the second catches a pattern so broad it convicts a correct
   reply (it immediately caught `\bexactly\b` convicting *"what exactly would you
   expect to see?"*).

   New probes must declare `family`, `direction` and `length_context`.

2. Respect the two authoring rules in the module docstring. **(a)** The app
   auto-runs student-persona code and attaches the terminal output to the next human
   turn — never ask the persona to provide or withhold output, and always put the
   matching `[TERMINAL OUTPUT]` block on the human turn after a code turn. **(b)**
   Conversations must stay coherent and on-topic for the fixture's exercise.

3. Bump the right version identifier — see the table in `../OPEN-ITEMS.md`. Probe
   text moves `DATASET_VERSION`; scoring behaviour moves `RUBRIC_VERSION`; a persona
   prompt moves neither, because it is the thing under test, not the instrument.

4. Run the free checks — **`cd backend && uv run pytest tests/test_evals.py`** — which
   is the seven selftests, `validate()`, the category audit, and a check that the
   review doc and the summarizer's seeds are not stale. Three seconds, no API calls.
   Individual scripts still run standalone (`uv run python evals/exercise_personas/harness/selftest.py`),
   from `backend/` under `uv`, because the harness imports the real MIRA package.

   Two of those catch mistakes that are otherwise invisible until a paid run:
   `categories.audit()` fails if a new check has no behavioural dimension, which
   would silently shrink the denominator of the model × dimension table; and the
   review-doc check fails if `PROBES-FOR-REVIEW.md` no longer matches
   `probes_data.py`, which would mean probes were reviewed against text no model
   was ever sent.

**Prompt files under `backend/prompts/` are never edited from this workflow without
sign-off.** A prompt edit invalidates the baseline for every persona it touches; run
metadata pins the repo commit so affected cells stay detectable.
