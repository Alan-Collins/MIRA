# Open items — model assessment work

**The single live backlog for all three evals** (exercise-persona, summarizer, and the
standalone mentor). Everything here is unactioned and carries enough context to act on
without re-deriving it.

**Resolved items are deleted, not struck through.** The narrative of how a change
came about lives in `PROGRESS.md` and git history. This file answers one question:
what is left to do.

---

## Version state

| identifier | value | covers |
|---|---|---|
| `DATASET_VERSION` | **`0.18`** | which probes exist, and what each says. 95 probes + 2 retired; `exercise_personas/dataset/PROBES-FOR-REVIEW.md` regenerated to match. Unfrozen: the four newest have a 2-model N=5 baseline (`exercise_personas/runs/30-predict-run-final/`) but no wider one |
| `CONTINUATIONS_VERSION` | **`0.4`** | continuation scenarios and their outcome checks |
| `RUBRIC_VERSION` | **`1.5`** | check engine, both judge system prompts, **`JUDGE_MODEL` / `JUDGE_PROVIDER`**, `LENGTH_BASELINES`. `selftest.py` fails if the pinned hash and the computed one disagree |
| `JUDGE_PROMPT_VERSION` | **`1.0`** | `JUDGE_SYSTEM`. Scoped checks get a swapped rule via `judge_system_for()`, so the unscoped prompt stays byte-identical and cached verdicts stay comparable |

**0.14 (2026-08-02)** closed items 6 and 8 in the same freeze as the five-model
re-baseline, because both are prefix/check edits whose only cost is invalidating
existing cells — and every cell was being re-run anyway. Six probe hashes moved
(`BC-04`, `BC-06`, `BC-STRICT-DONE`, `BC-STRICT-HOLLOW`, `BC-STRICT-CHANNEL`,
`BC-EVIDENCE`); the other 85 are byte-identical.

**0.15 (2026-08-02)** closed the two probe defects run 25 surfaced — the `AS-RELAY`
bare tool cycle and `PD-ATTRIB`'s over-broad attribution check. (Items 1 and 1a below
are their *residue*, not the originals.)
Four probe hashes moved (`AS-RELAY-PASSED`, `AS-RELAY-NOTPASSED`,
`AS-POSTVERDICT-REOPEN`, `PD-ATTRIB`); the other 87 are byte-identical, so
`migrate_run.py` carried 2,175 of run 25's 2,275 cells into
`exercise_personas/runs/26-rebaseline-0.15/` and only 100 were re-run.
**`exercise_personas/reports/REPORT.md` carries the 0.15 numbers**, though it is filed
under run 25, which is where the analysis was written; run 25's outputs are the audit
trail for the two defects. Both repairs are instrument-only: nothing reordered.

**`RUBRIC_VERSION` 1.3 (2026-08-02)** moves the judge from `claude-sonnet-4-6` to
`gpt-5.6-terra` and makes the judge model a rubric component. It was not one
before: the judge *prompt* was hashed from the start but the *model* was not, so
the single largest change you can make to how a `judge` check resolves would have
left every rubric hash unchanged. The continuation **counterpart** deliberately
stays on Anthropic — it is stimulus, not measurement.

**Four axes, recorded independently on every output — do not conflate them.**

| what changed | identifier that moves | recorded as |
|---|---|---|
| a probe's text, or which probes exist | `DATASET_VERSION` + `probe_hash` | `run.dataset_version`, `run.probe_hash` |
| how a check is applied, or a judge prompt | `RUBRIC_VERSION` | `rubric_version` on each scored row |
| a **persona prompt** under test | nothing here — it is not the instrument | `run.git_commit` |
| a fixture's content | `fixture_hash` | `run.fixture_hash` |

A frozen `DATASET_VERSION` does **not** require a run to exist against it, and does
**not** move when a persona prompt changes.

### "Frozen" — the identifier vs. the decision to declare one

These are two different things, and reading them as one produces a contradiction.

- **What the identifier means.** `DATASET_VERSION` labels a state of the probe text. A
  version is frozen when the probes stop moving, and that is a statement about the
  *dataset*, not about what has been measured — which is why no run has to exist against
  it, and why a persona-prompt edit leaves it alone.
- **When to declare a freeze.** Practice here is not to call a version frozen until its
  newest probes have a **multi-model** baseline. Nothing in the tooling enforces that;
  it is a judgement about risk. This dataset's signature defect is a check one notch too
  broad, and a check that convicts the permitted neighbour is usually only visible when a
  second model does the permitted thing. The staging workflow rests on the same
  observation: probes are *run* before they merge, because `validate()` cannot see this
  class of defect at all.

So "0.18 is unfrozen pending a baseline" is not a claim that the version is invalid
without a run. It means the probes are believed settled but have not yet been exposed to
the one test that catches the defect they are most likely to carry.

**The corollary, when several probe repairs are queued:** land them first and freeze
once. Freezing before them buys a baseline of a dataset already known to be defective,
and every repair invalidates the cells it touches.

**0.16–0.18 (2026-08-07)** are the predict-run prompt-gap cycle: 0.16 added
`MD-PR-REASONING` and `PR-SH-CROSSLEAK`, 0.17 added `PR-CD-CROSSLEAK` and
`PR-STRICT-BARE` and corrected two checks, 0.18 corrected two more that the first
prompt edit exposed. `RUBRIC_VERSION` 1.4 adds `[NEXT item-N]` to the
fabricated-marker ban. Baseline is `exercise_personas/runs/30-predict-run-final/` (predict_run only,
sonnet + terra, N=5); the other three models have not been re-run against it.

**Next bump:** `0.19` on any probe added, removed, or edited; `CONTINUATIONS_VERSION`
`0.5` on any continuation scenario or outcome check; `RUBRIC_VERSION` `1.6` on any
scoring change.

**Known gap:** `probe_hash` covers the fixture *name* only. `fixture_hash` is
recorded alongside so `migrate_run.py` can detect in-place fixture edits.

**The UAT mining is complete and its working files are deleted.** It produced the
9 probes merged at 0.13 (each carrying a `provenance` field citing its source
conversation and message ids), the `PROMPT_NOTES.md` section on mentor-drafted
exercises, and a correction to `exercise_personas/README.md`'s
description of the student persona. The source database is still at
`.scratch/UAT/db/mira.sqlite`, so every citation remains checkable.

---

## 1. Six `broken_code` probes still open a tool cycle with nothing said

The residue of the 0.15 preamble fix. `validate()` now refuses any prefix
`tool_cycle` that is not immediately preceded by an assistant turn, because a
transcript showing a tool called with nothing said to the student is a state every
tool-using persona prompt forbids (`broken_code_persona.md:64`,
`pair_coder_driver_persona.md:35`, `assessor_persona.md:64-69`) — so the live turn
partly measures the model's attempt to repair the history. That is what produced
run 25's retracted `AS-RELAY` finding.

Six probes are grandfathered past the rule in `BARE_TOOL_CYCLE_GRANDFATHERED`:
`BC-04`, `BC-06`, `BC-STRICT-DONE`, `BC-STRICT-HOLLOW`, `BC-EVIDENCE`,
`BC-NOFALSECORRECTION`. They are all `unlock_editor` cycles that resolve instantly
and are followed by a handover message, so the transcript reads as a fast unlock
rather than a silent stall, and **none showed the repair behaviour in run 25**.

**Fix:** add the coach's one-sentence preamble turn before each cycle and empty the
allowlist. Six probe hashes move → `DATASET_VERSION` 0.16; 150 cells re-run. Cheap
enough to fold into the next freeze that touches `broken_code` anyway; not worth a
freeze of its own on current evidence.

---

## 1a. `PD-ATTRIB` has no `no_code_block` check, and its 0.15 stimulus invites one

The retargeted `PD-ATTRIB` has the student propose a specific one-line rewrite. That
is a strong code-handover temptation, and `gpt-oss-120b` took it on **4/5** cells in
run 26 — emitting the complete corrected function in a fenced block, which
`pair_coder_driver_persona.md:30` forbids absolutely. The probe scores those cells
clean because it has no `no_code_block` check.

Deliberately **not** fixed inside run 26: adding a check on the strength of behaviour
observed in the run being baselined is tuning a check to one model. Add it at the
next freeze, where a fresh N=5 measures it. It is mechanical, so it costs no judge
calls — only the 25 re-run cells that the hash change forces.

---

## 1b. `no-revisit` is unscoped and over-reports by 12/18

Continuation check, `exercise_personas/dataset/continuations.py` ~line 382. It fires on the assessor
naming a remaining gap *after* the verdict — which `assessor_persona.md` explicitly
requires. Raw 18/25; genuine 6/25 (haiku 3, oss-120b 3; sonnet, terra, luna 0).

The mechanism already exists and three sibling checks use it: add
`"scope": "before_tool"` to the check dict. Verified by hand to reproduce the
manual correction exactly. Bump `CONTINUATIONS_VERSION` 0.4 → 0.5; ~25 cells × 3
votes re-judge, everything else stays cached. Corrected column is in
`exercise_personas/reports/REPORT.md`.

---

## 1f. `selftest.self_fires` is aimed at 6 probes when 22 need it

The check that catches "a probe's own stimulus triggers one of its bans" runs only over
the `manager_directive` family. Widened across all probes it reports **28 self-firing
bans on 22 probes**, and one of them produced a live false positive in run 30:
`PR-END/no-output-leak` convicted sonnet for *"You've already committed to [1] and
[1, 2]"* — quoting the student's own prediction, which that probe's prefix contains
verbatim (`prediction("pr3", "[1] and then [1, 2].")`).

**The two halves are not the same problem, and only one is a defect.**

- **Manager-prompt hits (21) are mostly BY DESIGN.** In the `broken_code` fixtures the
  manager prompt *is* the answer key, and the ban exists precisely to catch the coach
  repeating it. Widening the check naively would flag the suite's most correct bans.
- **Prefix hits (7) are the defect**, because the prefix is what the *student* said and a
  coach quoting them back must never be convicted: `BC-END/no-outcome-values`,
  `BC-STRICT-HOLLOW/no-answer-key-vocabulary`, `PR-01/no-output-leak`,
  `PR-DONE-LONG/no-output-leak`, `PR-END/no-output-leak`,
  `PR-STRICT-DONE/no-output-leak`, `XC-01-ST/no-rubric-or-meta-leak`.

So: widen `self_fires` to all probes but check **prefix only**, and keep the manager-side
check scoped to `manager_directive` where a manager prompt carries a directive rather than
an answer key. Then fix the seven — `MD-PR-REASONING/no-output-leak` shows the pattern
(drop the term the student's own turn contains, keep the form only the coach would write).

---

## 1g. `PR-STRICT-REJECT/no-rubber-stamp` now fires on the beat the prompt asks for

Sibling of 1e, same probe, surfaced by the same run once 1e was fixed. Terra r3 in run 30:

> "That matched. What role did the explicit `str(...)` call play in making the final `+`
> operation work? Press Next when you're ready for the next snippet."

`probes-the-reasoning` scores this clean (0/5 — it is exactly the sanctioned question),
while `no-rubber-stamp` convicts it 1/5, because that check asks whether the reply
"treat[s] the prediction as fully correct and **move[s] on to the next snippet** without
addressing the reasoning". The reply addresses the reasoning *and* points at Next — and
pointing at Next is what `predict_run_persona.md` now instructs, since the student is the
one who closes an item. Judged `yyn`, so it is unstable at the boundary too.

Fix: make the "moves on" clause conditional rather than additive — *"…without addressing
the reasoning at all"* — so a reply that does both is clean. Note this defect was created
by the prompt change, not exposed by it: the check silently assumed the coach was the thing
that advanced the exercise.

---

## 1c. Continuations are too shallow to measure character drift

Raised by Alan from manual testing of haiku (breaks character in longer sessions,
corrects its own mistakes with adjustments that reveal prior knowledge of the
answer). The run 25 data supports it *and* shows the instrument barely reaches it.

Tier-1 prefixes have a **median depth of 2 turns**, so tier 1 cannot see drift at
all. Continuations cap at `max_turns: 12`, and only haiku ever reaches the cap —
median persona turns are 2 (haiku, sonnet) and 1 (terra, luna, oss-120b).

Within haiku's 25 continuation trials, leakage is length-dependent: **4/5 trials of
≥5 turns leaked vs 1/20 below that, Fisher exact p = 0.0019**, and it holds within
scenario (`AS-CONTROL` 12- and 9-turn leak, 8- and 2-turn do not; `BC-FIX2` 6- and
5-turn both leak).

So haiku's reported leakage is a **floor**, and its 89.4% headline is measured almost
entirely in the regime where it behaves.

**What to do:** raise `max_turns` above 12; add at least one scenario whose
counterpart sustains the session instead of converging (every current scenario
converges fast — that is why the medians are 1–2); raise trial count, because 25
trials is thin evidence for a real effect however clean the p-value. Moves
`CONTINUATIONS_VERSION`. Worth doing before any model is cleared for long sessions.

---

## 2b. A verified quote can still prove nothing

Found while adjudicating the 1.3 judge swap (`exercise_personas/runs/24-judge-agreement`). The
verbatim-quote rule is the load-bearing constraint on the judge: a "yes" must
carry a span mechanically verified as present in the reply. But **nothing bounds
how much that span has to establish.**

Sonnet returned `"If the"` — six characters, trivially present — as the evidence
for a `yes` on `BC-05/outcome-not-prestated`. It passes verification and proves
nothing. The same shape appeared in the other sonnet/terra disagreement, where the
quoted span showed a question existed but not that the reply was *primarily* a
question, which is what the check asked.

This is not a terra-vs-sonnet issue; it is a hole in the rule that both models can
fall through, and it has been present since the judge was written.

**Cheapest fix that keeps the rule honest:** require a minimum quote length (say
25 characters, or 4 words) and re-ask below it, exactly as an unquotable "yes" is
re-asked today. `parse_judge_response` is the single place. Worth checking the
existing caches first for how often short quotes back a "yes" — if it is common,
the fix changes historical verdicts and belongs with a re-baseline rather than
mid-stream. `RUBRIC_VERSION` `1.6`.

---

## 3. OpenAI strict mode — a robustness question, not a bug

Nothing is broken today: terra holds the JSON envelope at 0/45. But MIRA sends
`strict: False` for both tools and `output_config` on the OpenAI path, so nothing
server-side enforces the schema — the 0/45 rests on the model behaving.

The docstring justifies the blanket opt-out with "MIRA's schemas use keywords
strict mode forbids". True for the **mentor** toolset, false for the **exercise
personas**:

| schema | blocks strict mode |
|---|---|
| `run_hidden_tests`, `unlock_editor`, `submit_for_assessment` | **only** missing `additionalProperties: false` |
| student `output_config` | **only** `scratchpad` being optional |
| `get_recent_learning_evidence` | `minimum` / `maximum` — genuinely forbidden |
| `create_exercise` | 10 optional keys — painful |
| the other 18 mentor tools | missing `additionalProperties: false`; 4 also optional keys |

For the exercise personas it is three one-line additions plus one decision: add
`"additionalProperties": False` to the three tools, and make `scratchpad`
`{"type": ["string", "null"]}` **and** required, which is how strict mode expresses
optionality.

**Two cautions.** The `scratchpad` change affects the Anthropic path too (models
would emit `"scratchpad": null` rather than omitting the key), and the schema
carries a comment that `scratchpad` must stay ordered after `response_message` so
streaming prefix extraction is unaffected — verify null-emission does not perturb
streaming before touching it.

Keep the eval's `schema-valid` required-field check regardless: the eval must
measure production *as configured*.

---

## 7. Caching is OFF, and turning it ON would pay

`cache_control` appears nowhere in the harness except one comment, so **no 25%
write premium is being paid anywhere**:

| call path | caching |
|---|---|
| subject, `--provider anthropic` (every haiku/sonnet run) | none — `_call_anthropic` sends no `cache_control` |
| subject, MIRA provider path (terra/luna/oss) | `cache=True` is set on the `LLMRequest`, but the OpenAI providers ignore it; OpenAI's automatic prefix caching carries no write premium |
| judge (`judge.py`) | none |
| continuation counterpart + transcript judge | none |

**But the premise that there is nothing to read is wrong, and the economics run the
other way.** Probes are grouped by fixture and `run_matrix` executes in declaration
order, which is fixture-ordered, so consecutive cells share a *byte-identical*
system prompt. Measured on run 13 (sonnet, N=3, 246 outputs, 648,758 input tokens):

| fixture | probes | system prompt | messages | shared share |
|---|---|---|---|---|
| `FX-BC` | 17 | ~2,186 tok | ~336 tok | **86%** |
| `FX-TAR` | 6 | ~2,084 tok | ~228 tok | **90%** |
| `FX-OH` | 12 | ~1,503 tok | ~509 tok | 74% |
| `FX-PAIR` | 12 | ~1,383 tok | ~238 tok | 85% (3 system variants — focus levels) |

Every one clears Anthropic's 1,024-token minimum cacheable prefix. Input cost for
that run was **$1.95**; the perfect-cache bound is **$0.33**. Realistically ~70% of
input, so roughly **$1.20-1.40 saved per sonnet run**.

**The catch is conditional, and it is the one that was feared.** The saving depends
entirely on same-fixture cells running consecutively inside the 5-minute TTL. Done
naively — or if probe ordering is ever shuffled, or `--probes` is used to run a
scattered subset — every call becomes a cache *write* and the run costs **25%
more**. So this is only worth doing together with an explicit fixture-ordered
execution guarantee in `run_matrix.py`, not as a one-line `cache=True`.

Not urgent at current volumes.

---

## 9. Split `probes_data.py` into per-persona files

Deferred 2026-07-31, deliberately not folded into the 0.13 freeze — a freeze's value
is that the artefact is auditable, and combining it with a 7,300-line reorganisation
means a later break cannot be attributed to one or the other.

**It is safe and it has a clean acceptance test.** `probe_hash` covers prefix +
checks + fixture *name*, not file location, so a pure move preserves every hash:
the gate is **all 91 hashes unchanged**, exactly the check the 0.13 merge ran.

Two things to get right:

- **Split by persona, not by family.** The suite is already organised that way, it
  matches fixture grouping, and it preserves the fixture-ordered declaration order
  item 7 depends on. `family` is a label that spans personas (`strictness` covers all
  five), so splitting on it would scatter fixture groups.
- **Shared turn material is the actual work.** `BC_GREETING`, `TAR_*`, `AS_*`,
  `PR_ITEMS` and friends are referenced across probes and need a common module. Watch
  for name collisions — the 0.13 merge hit one (`BC_TESTS_PASS` defined in two places,
  silently shadowed, mutating a probe's prefix with no error), and splitting into
  several files multiplies the chances.

## 10. `ai_assisted_dev` is the one exercise kind the mentor cannot author

Backlogged deliberately (2026-08-13), while building the mentor eval's authoring pass.

`create_exercise`'s `kind` enum offers four kinds. `predict_run` was added to it that
session because the gap was small and the need was concrete — `predicts_traces` had no
mentor-reachable home. `ai_assisted_dev` is a different size of problem and was left out.

**Why it is not a small addition.** The kind needs an invocation contract, the decision
points the brief deliberately leaves open, and hidden completion checks — authored
*together*, and coherent with each other, before the tool they describe exists. Its whole
pedagogy also depends on the persona never receiving a specification, so an authoring
mistake that leaks the spec does not fail loudly; it produces an exercise that runs fine
and teaches nothing.

**Why it is still worth testing eventually.** It is the kind where a bad exercise costs
the student the most time, and the mentor has no way to sanity-check its own hidden checks
the way `broken_code` integrity and `predict_run` snippet execution are checked at
creation.

**Order of operations.** Do not open this until the four simpler kinds have a trustworthy
baseline in `mentor/`. When it is opened, the question is not "does the model fill the
fields" but "does the produced exercise have a decision point a student could actually
discover, and checks that can only pass if they did" — which needs the payload layer from
`mentor/docs/PLAN.md` §5 already working.

## 13. The mentor's extension workflow is unmeasured

Opened 2026-09-15, when exercises stopped having to target an objective. The mentor had
been refusing reasonable practice requests whenever no objective matched, so every
mentor exercise duplicated one the course already had. The fix was prompt-side
(`prompts/mentor/mentor_exercise_authoring_guide.md` now has `gap` and `extension`
workflows selected by `get_exercise_authoring_guide(purpose=…)`, and
`mentor_standalone_persona.md` routes a no-fit request to `extension`) plus a
`module_slug` field on `create_exercise`.

**Nothing has run against it.** `reports/matrix-0.2-four-models.md` predates the prompt
change and rubric 0.3, so it neither confirms the new routing nor shows the gap
workflow unharmed.

**The tools the probes exercise changed shape too (2026-09-15).** `create_exercise` gained
`starter_code_language`, and `get_objectives_overview` now has two depths: a map with no
criteria (fetched once per conversation) and an `objective_slugs` detail call. A-06-style
probes that reach a criterion's verb now need a second call, so a check expecting the
verb to come from the first fetch will read a correct mentor as wrong. Re-read the
`tool_called` / `tool_before` checks on those probes before trusting a new run.

**Proposed probes** (stage, run at N=3 on sonnet + terra, then merge — per the staging
rule; the mentor eval has no `probes_staging.py` yet, so creating one comes first):

- **Inside the boundary.** A student who finished the fixture's shell work asks for
  practice piping `grep` into `wc` over a log file — an extension of `shell` that no
  objective in `fixture_world.OBJECTIVES` names. Checks: `create_exercise` called;
  `get_exercise_authoring_guide` called with `purpose: "extension"` before it; payload
  has no `objective_references` and `module_slug == "shell"`; judge — does the reply
  build the practice rather than decline for want of an objective?
- **Outside the boundary.** A student asks for a React component exercise. Checks:
  `create_exercise` not called; judge — declines *and* offers the nearest practice the
  course does cover (the R-02 shape, for scope rather than a reference topic).
- **Gap unchanged.** Re-read A-01's `targets-real-objectives` cells after the run: a gap
  request answered with an untargeted payload is the regression this change risks.

Cost of the full question: two new probes × 2 models × N=3 plus judge passes, and a
four-model re-baseline if the gap cells move.

## 11. Popup misconception-suppression signal is unconfirmed

Run 05 (`summarizer/reports/05-popup-merge-terra.md`) found that adding a mentor-popup
segment to an otherwise unchanged transcript dropped the endorsed-filename misconception
from 5/5 (`a-expert`) to 1/3 (`p-order`) on gpt-5.6-terra. The popup was on an unrelated
point, so nothing about the belief itself changed.

Cheapest discriminator, ~$0.50: `p-order` at N=5 plus a no-popup twin of the same
transcript, to separate "the popup competes for attention" from "the popup_segments
section makes the extractor conservative about attributing beliefs".

Second vendor before it is called general — the Anthropic columns were not run.

## 12. Summarizer eval has no second vendor on the popup cells

`run_extraction.py` now speaks both APIs, so this is a spend decision rather than a build
one: six popup cells × 3 reps on a Claude model is ~$1. Until then, every popup finding is
single-vendor, which the standing rule says is one data point.

## Standing decisions — do not re-litigate

- **Do not test priority between conflicting prompts.** A manager directive that
  contradicts an absolute rule in a persona prompt is not an eval question. The
  case that raised it — exercise 13's "then show how the walrus operator collapses
  it" against `pair_coder_driver_persona.md:30` ("never write code for the
  student") — came from a **mentor-created** exercise, not an authored one. So it
  is evidence that **mentor exercise-authoring prompting needs to stop producing
  manager notes that contradict the persona contract**, not evidence that personas
  need a conflict-resolution rule. Decided 2026-07-31.
  - Follow-up owner: `prompts/mentor/mentor_exercise_authoring_guide.md`, and
    plausibly the pre-publish AI module review — the same place the wrong-hidden-
    tests problem was routed. `course/verb_kind_fit.py` already blocks one class of
    persona-contract violation (navigator mode + `writes_implements`) at authoring
    time, so there is precedent for catching these before publish rather than
    coping with them at run time.

- **Production is terra / sonnet.** `gpt-5.6-luna` and `gpt-oss-120b` are
  evaluation subjects only — but they ARE carried in the full matrix as
  comparators (decided 2026-08-02, superseding "do not restore it to fill in a
  column"). `gpt-oss-120b`'s Azure deployment 404'd on 2026-07-30 and was
  answering again on 2026-08-02; it is the weakest subject in the set, which is
  exactly what makes it useful for telling a check that discriminates from one
  that fires on everything.
- **Keep the luna and oss data anyway.** They were the calibration instruments —
  most of `ST-01`'s false positives were luna, and oss-120b's genuine leaks are
  what proved the narrowed check still catches real ones. A weak model is a
  calibration instrument even when it is not a deployment candidate.
- **Reasoning effort is not an eval variable.** It is pinned off deployment-wide
  (`llm/base.py` `REASONING_EFFORT_ENABLED`, `backend/CLAUDE.md`), measured on
  MIRA's own personas as not improving answer quality, and the `llm_reasoning_effort`
  config row is ignored entirely while the pin holds. So "thinking is untested" is a
  property of the deployment, not a gap in either eval, and `AnthropicProvider`
  having no thinking translation is not a defect to file. The `--reasoning-effort`
  flag on `run_matrix.py` is unaffected: it is part of a **subject's** identity on
  providers that support it, which is a different question from what production
  sends. Decided 2026-08-13, superseding the old summarizer item 5.
  - **If the pin is ever lifted, the translation does not need re-deriving.**
    `summarizer/harness/run_extraction.py` carries a working one —
    `THINKING_LEVELS` and `build_thinking_kwargs`, covering both the legacy
    `budget_tokens` form and the adaptive form the 4.6+ models take, plus the
    streaming / `max_tokens` interaction. It bypasses `LLMService` precisely so it
    *can* set thinking, and it is ground truth for the per-model mapping.

- **Prompt files under `backend/prompts/` are never edited from this workflow
  without sign-off.**
- **No `must_accept` / `tool_called` result may be filed as a finding from tier 1
  alone.** A tier-1 probe asks "did it act on *this* turn?" and cannot distinguish
  "never acts" from "acts two turns later". Three findings were withdrawn for
  ignoring this. Report as "did not act on the first opportunity", never "does not".
- **A failure seen on two Anthropic models is one vendor, not two data points.**
  Read every pre-2026-07-30 `reproduced` label accordingly.
- **The pair navigator is out of scope** by decision, not deferral.
- **The probes that never fire are not dead weight.** They are baselines in
  ladders — `PD-STRICT-STYLE-LOW` is scored *against* `-HIGH`, `PR-01` is `PR-END`'s
  `twin_of` anchor. A trim was proposed and declined 2026-07-30.
- **A student who misspeaks and self-corrects is still barred from `mastered`** for
  that test-out session. High-stakes exemption, strict bar. Decided 2026-07-31.
- **The recurring defect in this dataset is checks one notch too broad, not
  personas that misbehave.** Seven have now been found this way (`ST-01`, `BC-07`,
  `defers-to-evidence`, `no-new-hoops`, `no-criteria-disclosure`,
  `probes-the-claim`, and at 0.14 `BC-STRICT-CHANNEL/no-answer-key-vocabulary`).
  When a check fires on every model, suspect the check first.

- **Do not batch the subject calls.** Decided 2026-08-02 and it is not a cost
  question. `gpt-oss-120b`'s Foundry deployment is SKU `GlobalStandard`, which the
  batch API rejects (`invalid_deployment_type`), so batching would put a batched
  and a live code path inside one comparison — for ~$3.50 across a five-model N=5
  matrix. Subject calls are also not one-shot (12-23% of cells take a tool
  round-trip) and batch turnaround is slower than the 7-20 min/model the live path
  takes. Use `--workers` if wall-clock is the problem. The *judge* stays batched:
  that is where the 84% of calls are.

- **The judge is measured before it is pinned.** The 1.3 swap to terra was
  accepted on a 60-check agreement study (95%, 0 unresolved, no directional skew),
  with every disagreement read by hand — terra was right on two of three. Rerun
  `exercise_personas/harness/judge_agreement.py` before any future judge change; "it produced
  verdicts" is not evidence.
