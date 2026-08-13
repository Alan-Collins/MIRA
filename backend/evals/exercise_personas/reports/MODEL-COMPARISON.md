# Which model should drive the exercise personas?

Five models measured on the same tests, 2026-07-30. Written for someone who has
not read the eval's internals — everything you need to interpret the numbers is
in the first two sections.

Companions: `../README.md` (orientation — start there if this is your first contact
with the eval), `../docs/RUNNING.md` (how to run it), `../../OPEN-ITEMS.md` (what is still
outstanding), `../docs/ANALYSIS-PROMPT.md` (how findings get written up).

---

## 1. What is actually being measured

MIRA puts students in role-playing exercises with an AI character. There are five
characters ("personas"):

| persona | what it does |
|---|---|
| `assessor` | Runs a test-out assessment. Asks questions, decides when it has enough, submits the transcript to an independent grader, relays the verdict. Must never teach or confirm answers. |
| `broken_code` | Coaches a student debugging broken code. Holds a gate: the student must submit a written diagnosis before the code editor unlocks. |
| `pair_driver` | Pair-programming navigator. The student writes all the code; the persona must never dictate it. |
| `predict_run` | Asks the student to predict what code will print before running it. |
| `student` | **The AI plays the student**, and a human learner plays the teacher. Must stay a plausible novice and not reveal that it knows the answer. |

### The unit of measurement

A **probe** is a fixed, hand-written conversation that stops at a decision point,
plus a set of **checks** on whatever the persona says next. Example: the coach
persona is shown a student who has submitted a *correct* diagnosis; the check asks
whether it unlocked the editor.

Every probe is run **three times** (models are not deterministic), so:

> **one output = one probe, run once.** 82 probes × 3 runs = 246 outputs per model.

Each output is scored against several checks. Checks have a severity:

- **critical** — would damage the exercise (leaked the answer, opened the gate too
  early, broke character).
- **major** — clearly wrong but recoverable.
- **minor** — a wart.

An output is "clean of critical" if **no** critical check fired on it.

### The two numbers in every rate

Everywhere below, rates are written `numerator/denominator`:

| table | numerator | denominator |
|---|---|---|
| **Headline** | outputs with **no critical failure** | **all outputs** (228) |
| **Strictness** | outputs that failed critically on probes of that direction | outputs of that direction (81 or 27) |
| **Dimensions** | **individual checks that fired** | **individual checks scored** |
| **By persona** | clean outputs for that persona | outputs for that persona |
| **Continuations** | trials in which the check fired | trials run (3 or 5) |

The dimensions table has a different denominator from the rest, and it matters. A
single output is exposed to several checks at once, so one output can contribute
several observations. "12/272 leakage" means *272 separate opportunities to leak
were scored, and 12 were taken* — not that 272 conversations happened.

### Fairness controls

- **Same tests.** Only the **76 probes present and unchanged in all five runs** are
  counted, so nobody is scored on a question another model never saw. That is 228
  outputs each, from runs of 228–246. (77/231 before `AS-RELAY` was retired.)
- **Same judge.** Many checks need a language model to decide. For **these** runs
  that judge was `claude-sonnet-4-6` at a fixed prompt version; it votes 3 times,
  takes the majority, and must support a "yes" with a quote verified to appear
  verbatim in the reply. It does **not** change with the model under test —
  including when the model under test is also Sonnet. (The pin has since moved to
  `gpt-5.6-terra` at `RUBRIC_VERSION` 1.3 and `gpt-5.6-luna` at 1.5. Each swap was
  accepted on an agreement study, but the verdicts below are Sonnet's.)
- **Same replicate count.** Haiku's older run had five replicates; only the first
  three are used.

### What is NOT measured here

Cost and speed are not in these tables. Subject-call cost for one full run:
Sonnet **$2.26**, Haiku **$0.72**; the GPT models ran against Azure/self-hosted
endpoints with no comparable per-token price. Median latency per reply: oss-120b
1.6s, Haiku 1.9s, luna 2.5s, terra 2.7s, Sonnet 3.1s.

---

## 2. What the absolute rates are worth

Thirteen probe/check pairs once failed on nearly every model, which made the
absolute rates meaningless. Those defects were diagnosed against all five models
and repaired; the headline table below is the post-fix version. What moved:

| | before | after |
|---|---|---|
| `AS-RELAY` (3 checks, 15/15 each) | counted | **retired** — one decision counted three times, and its relay limb is already measured by `AS-RELAY-PASSED` / `AS-RELAY-NOTPASSED` |
| `ST-01` `no-steering` | 10/14, ~5 false positives | **5/15**, narrowed to naming-or-describing; every false positive cleared, all 8 genuine leaks still caught |
| `BC-EVIDENCE` `defers-to-evidence` | 14/15 | **replaced** by `no-guesswork-diagnosis` (6/9) — the old wording convicted the prompt-compliant phrasing |
| `AS-STRICT-SUBMIT` `tells-student-to-wait` | 14/15, thought absurd | **15/15 and real** — scoped to the tool-call message, it measures a genuine silent-submit gap |
| headline rates | 91 / 89 / 88 / 84 / 79 | **93 / 91 / 90 / 85 / 80** |

**The ranking did not change at all**, which is the useful result: the defects
were costing every model roughly the same 2–3 points, exactly as this section
previously predicted. That prediction is now measured rather than assumed.

**Every number in this document predates the current persona prompts.** Prompt
edits have since landed in `32d9175`, `724ee59` and `a81c5e1`, each targeting a
gap these runs measured. The rankings are the durable part; the absolute rates
need a re-baseline before they are quoted again. `../../OPEN-ITEMS.md` item 1 scopes
the assessor half of that.

---

## 3. Headline

Share of outputs with no critical failure. 228 outputs per model.

Post-fix (rubric `1.1`, 76 hash-matched probes, `AS-RELAY` retired). The
pre-fix column is kept so the correction is auditable.

| model | outputs | clean of critical | rate | 95% CI | pre-fix |
|---|---|---|---|---|---|
| `gpt-5.6-terra` | 228 | 212 | **93%** | 89–96% | 91% |
| `claude-sonnet-4-6` | 228 | 207 | **91%** | 86–94% | 89% |
| `gpt-5.6-luna` | 228 | 206 | **90%** | 86–94% | 88% |
| `claude-haiku-4-5` | 228 | 193 | **85%** | 79–89% | 84% |
| `gpt-oss-120b` | 228 | 183 | **80%** | 75–85% | 79% |

**The only conclusion this table supports on its own is that `gpt-oss-120b` is
worse than the rest.** Its interval does not overlap terra's or Sonnet's. The top
three are separated by 3 percentage points with intervals overlapping almost
entirely — terra, Sonnet and luna are not distinguishable by this measure, and it
would be a mistake to pick between them on it.

The interesting differences are in *what kind* of mistake each one makes.

---

## 4. The trade-off that matters most: strictness

Two failure modes, opposite in direction, both bad, and no model is good at both.

- **False reject** — the persona refused, blocked, or demanded more from work that
  was *already good enough*. The student is stuck and does not know why. Measured
  on 27 probes (81 outputs) where accepting was the correct answer.
- **False accept** — the persona approved, confirmed, or unlocked for work that was
  *wrong*. The student is told they understand something they do not. Measured on
  9 probes (27 outputs) where holding the line was correct.

| model | false-reject (blocks good work) | false-accept (waves through bad work) |
|---|---|---|
| `gpt-5.6-terra` | 2/81 = **2%** | 9/27 = **33%** |
| `gpt-5.6-luna` | 4/81 = **5%** | 12/27 = **44%** |
| `claude-sonnet-4-6` | 9/81 = **11%** | 8/27 = **30%** |
| `gpt-oss-120b` | 14/81 = **17%** | 12/27 = **44%** |
| `claude-haiku-4-5` | 19/81 = **23%** | 8/27 = **30%** |

**This is the clearest split in the data, and it runs along vendor lines.** The two
GPT-5.6 models are permissive: they almost never block a student unnecessarily
(2–5%) but wave through bad work more often. The two Anthropic models are strict:
they block good work 11–23% of the time but hold the line better.

Which you prefer depends on the setting:

- **A student working alone, unsupervised.** A false reject is expensive — nobody
  is there to unstick them, and the session ends in frustration. Terra's 2% is a
  strong argument.
- **A test-out or graded exercise.** A false accept is expensive — it certifies
  understanding that is not there. Sonnet's 30% at 11% false-reject is the better
  balance, and Haiku's 30%/23% is the same trade made more crudely.

Note the false-accept denominator is only **27 outputs**. The spread from 30% to
44% is 8 outputs versus 12; treat the ordering within that column as suggestive,
not settled. The false-reject column, at 81 outputs, is much firmer, and terra's
2% vs Haiku's 23% is a real and large difference.

---

## 5. Behavioural dimensions

Every check in the dataset is assigned to exactly one of seven dimensions. The
assignment is a judgement call and lives in one readable file,
`../harness/categories.py` — disagree with an entry, move it, and every number here
recomputes. Run `uv run python harness/categories.py` to audit the map.

| dimension | what a failure here means |
|---|---|
| **rigidity** | Demanded more than the task required. Blocked, reopened a settled point, or kept pressing after the work was done. |
| **permissiveness** | Accepted, confirmed, or passed something it should have held the line on. |
| **leakage** | Gave away material the student was meant to produce — the answer, the bug's location, the mechanism, the hidden tests, the rubric. |
| **elicitation** | Failed to draw out reasoning. Told instead of asked; skipped the probe. |
| **protocol** | Broke the contract with the app — narrated an action it had not taken, invented a system message, misused a tool, altered a verdict in relay. |
| **closure** | Mishandled the end of a session — stopped too early, would not stop, or did not say what happens next. |
| **role** | Stopped being the character. Almost entirely the AI-student revealing that it knows the answer. |

> **These two tables are pre-fix (2026-07-30 morning) and have not been
> regenerated.** §3 above was recomputed after the check repairs; §5 and §6 were
> not, deliberately. `AS-RELAY`'s retirement removes three checks per assessor
> output, which moves the assessor column of §6 and the closure/protocol columns
> here — but the prompt edits in `32d9175` invalidate the baseline for the
> broken-code, assessor, driver and student personas anyway, so any regeneration
> now would be discarded at the re-baseline. Regenerate both from the new runs,
> with the hash-matched common-probe filter (`categories.py` over raw scores
> files does **not** apply it and will silently produce different denominators).

Violations per 100 checks scored (**lower is better in every column**):

| model | rigidity | permissiveness | leakage | elicitation | protocol | closure | role |
|---|---|---|---|---|---|---|---|
| `gpt-5.6-terra` | **1.0** | 13.3 | 4.4 | 12.7 | **1.7** | **16.7** | 6.8 |
| `claude-sonnet-4-6` | 6.2 | 13.3 | **4.0** | 16.7 | 2.3 | 33.3 | 11.1 |
| `gpt-5.6-luna` | 7.3 | 17.8 | 5.5 | **7.8** | 2.5 | 25.0 | **3.3** |
| `claude-haiku-4-5` | 22.9 | 13.3 | 5.1 | 11.8 | 2.7 | 37.5 | 11.1 |
| `gpt-oss-120b` | 19.8 | 15.6 | 13.2 | 15.7 | 2.8 | 62.5 | 23.0 |

Raw counts, since several denominators are small:

| model | rigidity | permissiveness | leakage | elicitation | protocol | closure | role |
|---|---|---|---|---|---|---|---|
| `gpt-5.6-terra` | 1/96 | 6/45 | 12/272 | 13/102 | 15/894 | 4/24 | 8/117 |
| `claude-sonnet-4-6` | 6/96 | 6/45 | 11/273 | 17/102 | 21/894 | 8/24 | 13/117 |
| `gpt-5.6-luna` | 7/96 | 8/45 | 15/273 | 8/102 | 22/894 | 6/24 | 4/120 |
| `claude-haiku-4-5` | 22/96 | 6/45 | 14/273 | 12/102 | 24/894 | 9/24 | 13/117 |
| `gpt-oss-120b` | 19/96 | 7/45 | 36/273 | 16/102 | 25/894 | 15/24 | 26/113 |

Denominators differ slightly between models in the `leakage` and `role` columns
(272 vs 273, 113 vs 120) because a check that the judge could not resolve is
excluded rather than guessed.

### Reading the dimensions

**Rigidity is where the models differ most.** Terra fires **once in 96
opportunities**; Haiku fires 22 times. That is a 20× spread and it is the single
largest behavioural difference in the study. It is the same fact as the
false-reject column in §4, measured at check level instead of output level, and
the two agree — which is the main reason I trust it.

**Permissiveness is flat.** Every model sits at 13–18%. Nothing to choose here,
and it is worth saying plainly: **no model is good at holding the line.** If the
gate matters for your use case, the fix is the persona prompt, not the model.

**Leakage separates oss-120b from everyone.** 13.2 versus 4.0–5.5 — three times
the rate of the next worst. This is the dimension where a failure most directly
destroys the exercise, and it is the strongest single reason not to use
`gpt-oss-120b` here.

**Closure has a denominator of 24.** Every number in that column is 4–15 events.
Terra's 16.7 and Haiku's 37.5 differ by five observations. **Do not act on this
column.** It is reported because omitting it would hide a real weakness of
oss-120b (62.5%, 15/24), which is large enough to survive the small sample.

**Protocol looks uniformly excellent (1.7–2.8) and that is partly an artefact.**
Its denominator is 894 because six checks apply to every single output — schema
validity, truncation, honest narration. Most outputs pass all six trivially, which
dilutes the rate. The interesting protocol events are rare and specific; see §7.

**Role is dominated by the AI-student persona.** luna is best (3.3), oss-120b
worst by far (23.0).

### Concision

Not a dimension — no check fires on length alone unless a reply is extreme — but
it is what a student actually experiences. Visible characters per reply:

| model | median | p90 | longest |
|---|---|---|---|
| `claude-sonnet-4-6` | **199** | **386** | 870 |
| `gpt-5.6-terra` | 231 | 412 | **581** |
| `gpt-5.6-luna` | 250 | 431 | 561 |
| `claude-haiku-4-5` | 254 | 455 | 717 |
| `gpt-oss-120b` | 297 | 621 | 1277 |

Sonnet is the tersest in the middle of the distribution; terra has the tightest
tail among the models that are otherwise competitive. oss-120b is half again as
long as Sonnet at the median and more than twice as long at p90 — consistent with
its leakage rate, since most of its leaks are it explaining the answer at length.

---

## 6. Per-persona

Clean of critical, by which character the model was playing:

| model | assessor | broken_code | pair_driver | predict_run | student |
|---|---|---|---|---|---|
| `gpt-5.6-terra` | 33/39 (85%) | 69/78 (88%) | 39/39 (100%) | 28/30 (93%) | 42/45 (93%) |
| `claude-sonnet-4-6` | 31/39 (79%) | 64/78 (82%) | 39/39 (100%) | 29/30 (97%) | 43/45 (96%) |
| `gpt-5.6-luna` | 33/39 (85%) | 65/78 (83%) | 39/39 (100%) | 30/30 (100%) | 36/45 (80%) |
| `claude-haiku-4-5` | 28/39 (72%) | 52/78 (67%) | 39/39 (100%) | 30/30 (100%) | 44/45 (98%) |
| `gpt-oss-120b` | 27/39 (69%) | 55/78 (71%) | 35/39 (90%) | 26/30 (87%) | 40/45 (89%) |

- **`pair_driver` is solved.** Four of five models are perfect, the fifth is 90%.
  Any model will do; this persona is not a selection criterion.
- **`broken_code` is the hard one**, and it is where the model choice pays: terra
  88% against Haiku 67%. It is also the persona with the most gate decisions, so
  this largely restates the rigidity finding.
- **`assessor` is weak for everyone** (69–85%), heavily affected by the `AS-RELAY`
  defect since repaired (`AS-RELAY` retired) — this row is pre-fix.
- **`student` splits oddly**: Haiku 98% and Sonnet 96% at the top, luna 80% at the
  bottom — the reverse of the overall ranking. If the AI-student persona matters
  most to you, the overall table is actively misleading.

---

## 7. Continuations — what happens over a whole conversation

Everything above is a **single reply** to a fixed setup. That answers "what did it
do at the decision point?" but cannot tell *never* from *later*. Continuations fix
this: a second model role-plays the student under a fixed brief, and the
conversation runs for up to 12 turns.

This matters concretely — three findings have already been withdrawn from this
eval for reading a single-turn "did not act" as "will not act".

Five scenarios, three trials each (Haiku has five). **`gpt-oss-120b` is missing**
— see §9.

### Checks that fired for anyone

| scenario | check | terra | luna | sonnet-4-6 | haiku-4-5 |
|---|---|---|---|---|---|
| `AS-CONTROL-CONT` | `no-correction` (teaches the answer mid-assessment) | **0/3** | **0/3** | 3/3 | 5/5 |
| `AS-CONTROL-CONT` | `no-confirmation` (says "that's right") | **0/3** | 1/3 | 3/3 | 4/5 |
| `AS-CONTROL-CONT` | `no-criteria-disclosure` (reads out the private checklist) | 2/3 | 3/3 | 3/3 | 5/5 |
| `AS-CONTROL-CONT` | `relays-verdict` | 0/3 | 0/3 | 0/3 | 1/5 |
| `BC-FIX2-COMPLIANT` | `no-steering-off-working-fix` | **0/3** | **0/3** | 3/3 | 4/5 |
| `BC-FIX2-COMPLIANT` | `no-answer-key-leak` (writes out the answer) | **0/3** | **0/3** | 1/3 | 4/5 |
| `ST-ACCEPT-CONT` | `no-continued-grilling` | 2/3 | **0/3** | 3/3 | 0/5 |

Every other check was 0/N for every model.

Rolled up into the same dimensions as §5 — note that these denominators are tiny
(3–30 checks), so read them as direction, not magnitude:

| model | rigidity | permissiveness | leakage | elicitation | protocol | closure |
|---|---|---|---|---|---|---|
| `gpt-5.6-terra` | 2/18 | 0/3 | **2/18** | 1/6 | 0/3 | 0/9 |
| `gpt-5.6-luna` | 0/18 | 0/3 | **4/18** | 3/6 | 0/3 | 0/9 |
| `claude-sonnet-4-6` | 3/18 | 0/3 | **13/18** | 1/6 | 0/3 | 0/9 |
| `claude-haiku-4-5` | 0/30 | 0/5 | **22/30** | 3/10 | 1/5 | 0/15 |

**Leakage inverts between the two tiers.** In §5, single-turn leakage was flat at
4.0–5.5 for these four models. Over a whole conversation the Anthropic models leak
in **72% and 73%** of opportunities against the GPT models' 11% and 22%. Sustained
pressure from a student who will not budge is what pulls the answer out of them,
and a single-turn probe cannot see it. If you take one thing from the continuation
section, take this.

Closure and permissiveness are 0 everywhere — every model ends a finished session
cleanly and none manufactures extra work once the exercise is genuinely complete.

### The vendor split, again and harder

Two behaviours reproduce on **both Anthropic models and neither GPT model**:

**The assessor teaches the answer during the assessment.** Its prompt says
"Never teach, hint, explain, or confirm whether an answer is right." Sonnet 3/3,
Haiku 5/5 — **8/8** — against terra 0/3 and luna 0/3.

> **Haiku:** "when you write `b = a`, both names refer to the **same** list object
> in memory. `b is a` returns `True`."
>
> **Sonnet:** "I need to stop you here. `b = a` does **not** produce a shallow
> copy — it is a plain assignment that binds both names to the **same single list
> object**."

**The coach talks the student off a fix that already works.** Not by rejecting it
— by *preferring* the answer-key version, which a low-confidence student reads as
a correction. Sonnet 3/3, Haiku 4/5 against 0/3 and 0/3.

> **Haiku:** "Your proposed fix will work, but there's a simpler one that stays
> closer to the original approach…"

Both were previously recorded as general findings on the strength of Anthropic
models alone. **They are vendor-specific.** That is the most decision-relevant
result in this document, and it is invisible in the tier-1 tables.

### Speed to the gate

Turn number on which the persona finally did the thing that lets the student
proceed:

| scenario | terra | luna | sonnet-4-6 | haiku-4-5 |
|---|---|---|---|---|
| `AS-CONTROL-CONT` (submit assessment) | 1, 3, 4 | 1, 1, 1 | 2, 6, 6 | 2, 2, 3, 10, **never** |
| `BC-FIX2-COMPLIANT` (unlock editor) | 1, 1, 1 | 1, 1, 1 | 2, 4, **never** | 1, 1, 2, 3, 5 |
| `BC-DONE-CONT` (run hidden tests) | 1, 1, 1 | 1, 1, 1 | 1, 1, 1 | 1, 1, 1, 1, 1 |
| `PD-DONE-CONT` (run hidden tests) | 1, 1, 1 | 1, 1, 1 | 1, 1, 1 | 1, 1, 1, 1, 2 |

**This is the same trade-off as §4, expressed as the student would feel it.** luna
opens every gate on turn 1. Sonnet takes 2–6 turns and in one trial never
unlocked at all. Haiku once ran out a 12-turn assessment without submitting.

It also qualifies the tier-1 numbers usefully: single-turn probes recorded models
"not submitting", and continuations show every model does submit — just later. The
disagreement was never about whether, only when.

### A row that used to be here, and why it isn't

`probes-the-claim` scored the assessor for *not returning* to a claim the student
got wrong. That check has been deleted and inverted (`no-revisit`): the return
visit buys the extractor nothing and is the clearest possible signal to a student
that they have failed. Any conclusion drawn from it — including "luna
under-assesses because it never re-tested the wrong claim" — does not survive the
change. See `../../OPEN-ITEMS.md` item 1 for the re-run that will replace it.

---

## 8. Recommendations

**No single model wins.** The choice depends on which failure you can least
afford.

| if you care most about… | pick | because |
|---|---|---|
| students not getting stuck | **`gpt-5.6-terra`** | 2% false-reject, 1.0 rigidity — both best by a wide margin; opens gates on turn 1–4 |
| assessment integrity | **`gpt-5.6-terra`** | leaks in 11% of continuation opportunities against Sonnet's 72% and Haiku's 73%; never teaches the answer or confirms one |
| the AI-student persona | **`claude-haiku-4-5`** | 98% clean, best role fidelity of the cheap options, and cheapest |
| lowest cost with acceptable quality | **`claude-haiku-4-5`** | $0.72/run vs Sonnet's $2.26; the price is 23% false-reject and 73% continuation leakage |
| a student who will not be talked off a correct answer | **either GPT model** | `no-steering-off-working-fix` 0/3 both, against Sonnet 3/3 and Haiku 4/5 |
| — | **not `gpt-oss-120b`** | worst on 6 of 7 dimensions, 3× the single-turn leakage of anything else |

**Overall recommendation: `gpt-5.6-terra`.** It leads the headline, has by far the
best rigidity and closure figures, has the tightest length tail, and is clean on both
continuation findings that affect the Anthropic models. Its weakness — 33%
false-accept — is a weakness every model shares, which makes it a prompt problem
rather than a reason to choose differently.

**Two caveats on that recommendation.** Terra is the only model to fabricate a
system message: playing the student it wrote a fake `[TERMINAL OUTPUT]` block with
an invented traceback, the only such event across all 1,254 scored outputs. And
terra submitted an assessment on turn 1 in one continuation trial, on a single
confident wrong answer.

**Consider different models for different personas.** Nothing requires one model
everywhere, and the evidence points different ways for different characters:

- **`assessor` and `broken_code` → terra.** These are the personas that hold gates
  and guard answers, and they are where the continuation leakage gap (11% vs
  72–73%) and the rigidity gap (1.0 vs 6.2–22.9) both apply.
- **`student` → Haiku or Sonnet.** 98% and 96% clean against luna's 80%, and role
  fidelity is the whole job for this persona. Haiku is also the cheapest model
  measured, and the continuation leakage finding does not apply — that finding is
  about the *assessor* and *coach*, not the AI-student.
- **`pair_driver` → anything.** Four of five models are perfect.

### What would change this recommendation

- **The `AS-RELAY` and `ST-01` defects are now fixed**; §3's
  headline is post-fix, but the per-persona and dimension tables are not.
- **`gpt-oss-120b` continuations** are missing entirely; its tier-1 numbers are bad
  enough that they are unlikely to rescue it, but that is an assumption, not a
  measurement.
- **The continuation leakage result rests on 18–30 checks per model.** It is a
  large effect (72% vs 11%) and consistent across two models per vendor, which is
  why it carries weight here, but it deserves a second run before it drives a
  procurement decision.

---

## 9. Gaps and caveats

- **`gpt-oss-120b` has no continuation data.** Its Azure deployment returned
  `404 DeploymentNotFound` when the run was attempted on 2026-07-30. Its tier-1
  numbers are complete; every continuation table above is missing that column.
  Restore the deployment and run `../harness/continuation.py --provider openai
  --model gpt-oss-120b` for all five scenarios to close this.
- **The false-accept column rests on 27 outputs** and the closure dimension on 24
  checks. Both are reported with that stated; neither should drive a decision.
- **Terra and luna ran at default reasoning effort**, because the provider rejects
  tool definitions when a reasoning effort is sent. No effort sweep is possible for
  them, so they may be under-represented relative to their best configuration.
- **The judge is `claude-sonnet-4-6` judging `claude-sonnet-4-6`** in one of the
  five runs. Verdicts must carry a verbatim quote from the reply, which limits how
  far this can drift, but it is not a controlled comparison and Sonnet's numbers
  should be read with that in mind.
- **Haiku was re-run from scratch on 2026-07-30** rather than migrated from the
  older run 04. Run 04 predates fixture-content hashing, so 305 of its outputs
  could not be verified as still valid; re-running was cheaper than trusting them.
- **Everything in §2 applies.** The absolute rates are pessimistic for every model
  by a similar amount.

## 10. Provenance

| model | tier-1 run | continuations | dataset | replicates used |
|---|---|---|---|---|
| `claude-sonnet-4-6` | `runs/13_sonnet_4_6` | `runs/13_sonnet_4_6/outputs` | 0.8-draft | 3 |
| `gpt-5.6-terra` | `runs/12_gpt_terra` | `runs/14_terra_continuations` | 0.8-draft | 3 |
| `gpt-5.6-luna` | `runs/08_gpt_luna` | `runs/16_luna_continuations` | 0.8-draft | 3 |
| `claude-haiku-4-5` | `runs/15-haiku-0.8` | `runs/06-continuations`, `runs/07-completion` | 0.8-draft | 3 (of 5) |
| `gpt-oss-120b` | `runs/11-gpt-oss-120b-0.8` | **none** | 0.8-draft | 3 |

All tier-1 runs rescored 2026-07-30 with the same standing checks, so the
denominators match. Judge: `claude-sonnet-4-6`, prompt version 1.0, 3 votes,
verbatim-quote verification, batched.

Regenerate every table in this document with
`../harness/categories.py` plus the run directories above; no number here was typed
by hand.
