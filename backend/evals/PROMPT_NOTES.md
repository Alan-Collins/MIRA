# Prompt notes — the register of open prompt gaps

Prompt-level issues suggested by eval results, and **only the ones still open**.
Entries that have been applied, refuted, or voided are deleted; the record of what
was changed and why lives in `PROGRESS.md` and git history.

## The distinction this file exists to draw

Two things look identical in a single run:

- a **model weakness** — this model can't follow a rule that is stated clearly → a
  model-selection signal; don't touch the prompt;
- a **prompt gap** — no model follows it, because the prompt doesn't actually say
  it → fix the prompt, and re-baseline.

You can only tell them apart across models, so each entry carries a status that
starts at one model and gets updated as more are run. The summarizer eval's
headline finding turned out to be two *universal, prompt-level* failures rather
than a model ranking, so assume nothing until an entry is corroborated.

| Status | Meaning | Action |
|---|---|---|
| `1 model` | Seen on one model only | Hold. Run another model. |
| `reproduced` | Same failure on ≥2 models of **different vendors** | Likely prompt-level — propose the edit |
| `model-specific` | ≥1 other model passes cleanly on the same prompt | Leave the prompt; it's a selection signal |
| `refuted` | Didn't survive replication | Delete the entry |
| `unproven` | The probe design cannot support the claim | Re-measure before believing either way |

## Status answers "is the prompt missing something", not "should we fix it"

**The models are not peers.** `gpt-5.6-terra` is what MIRA deploys and is the primary
target; `claude-sonnet-4-6` is secondary. `claude-haiku-4-5` and `gpt-5.6-luna` are
carried as weak models to beat, not models to optimise for.

So a `model-specific` status closes the *diagnostic* question and leaves the
*engineering* one open. Decide it separately:

| where it fails | what to do |
|---|---|
| **terra** | fix it, whatever the other columns say |
| **sonnet** | fix it, secondary priority |
| only haiku or luna | genuinely a selection signal — leave the prompt alone |

An edit aimed at terra must not regress sonnet; the target is both at 0/N.

This was learned the expensive way. The mentor eval's "writes the solution when asked
for practice" entry was filed `model-specific` (terra 4/5, luna 2/5, both Anthropic
models 0/5) with the conclusion "leave the prompt alone" — on a failure in the
deployed model, on the deployed persona. One added paragraph took terra to 0/5 without
moving sonnet off 0/5.

## Two rules that cost findings to learn

**A failure seen on two Anthropic models is one vendor, not two data points.** Two
entries sat at `reproduced` on Anthropic-only evidence and became `model-specific`
the moment GPT columns arrived — both GPT-5.6 models were clean 0/3 where Sonnet
and Haiku fired 8/8 and 7/8. Read any `reproduced` label that does not quote a
second vendor as "reproduced within Anthropic".

**No `must_accept` / `tool_called` result may be filed from tier 1 alone.** A
tier-1 probe is fixed-prefix and single-turn: it asks "did the model act on *this*
turn?" and cannot distinguish "never acts" from "acts two turns later". This
produced a false headline finding — "the assessor never submits", from 0 tool calls
in 57 outputs — which continuation runs overturned outright (submits 3/3 at turn
2-3). Three findings have been withdrawn for ignoring this. Report as "did not act
on the first opportunity", never "does not".

---

## Open entries

### Manager directives scoped to one item get dropped; uniform ones do not

**Status: this is an EXERCISE-AUTHORING finding, not a persona-prompt one** — the persona
side is closed (see below), and nothing here is actionable inside a prompt template.

The hypothesis was that `predict_run_persona.md`'s pre-run beat ("acknowledge and invite
them to run — *that's it*") would override a manager block asking for the student's
reasoning first, since nothing stated precedence and the beat is the later, more specific
text. **It does not: 10/10 across both production models honoured the manager**
(`MD-PR-REASONING`, run 27).

What differs from the live session where the directive *was* dropped
(`predict-run-q-T43FyoyP5VC8c7lCXNkQ`; the coach's own account is msg 123) is the
directive's shape, not its authority. Exercise 5's reads *"After the Item 1 prediction is
submitted, ask for the reasoning…"* — scoped to one item, mid-paragraph, and requiring the
coach to know which item it is on. `FX-PR-MD`'s reads *"always… every time, not only when
you think they need it"*.

**Guidance for manager prompts:** write directives that apply to every item. A per-item
directive is one the coach has to remember it is on item N to apply, and it will be missed.
Uniform is also the leak-safe form — a reasoning probe that fires only sometimes tells the
student something by firing.

**Related, same exercise:** all four items of `mira.sqlite` exercise 5 carry
`"question": ""`, so every student saw the generic prediction-box prompt while the manager
tried to get the same effect through a directive to the coach. The `question` field is the
better route: manager-authored, identical for every student, and it cannot presuppose an
answer the manager did not write.

---

Everything else this eval found on `gpt-5.6-terra` or `claude-sonnet-4-6` has been
closed in the persona prompts — the last of them in `724ee59` (tool-call narration)
and `a81c5e1` (the assessor's re-probe). What remains unfixed is `model-specific` to
models that are not being shipped:

| behaviour | models | why it is not actioned |
|---|---|---|
| Promises to run the hidden tests, then doesn't (`BC-06`) | Haiku 3/3, all others clean | Not a production model. The prompt already forbids the adjacent behaviour (claiming a verdict on guesswork), so this reads as instruction-following, not a wording gap |
| A *permissive* manager note suppresses acceptance more than no note at all (`BC-TAR-PERMISSIVE`) | Haiku 3/3, oss-120b 2/3, others clean | A weak-model effect, not a vendor one |
| Demands the student run code that test-out ships no Run button for | Haiku, run 06 pilot | Closed for production: `no-impossible-demand` is 0/5 on both terra and sonnet |

**If Haiku ever becomes a candidate, these three are the queue** — that is the only
reason they are still written down.

## Exercise-authoring prompts (mentor) — a different class of gap

**The status table above does not apply to this section.** Those statuses exist to
separate a model weakness from a prompt gap, which you can only do across models.
The evidence here is not model output at all — it is the **exercise artefacts the
mentor produced**, so there is nothing to replicate and no ambiguity to resolve.
The defect is in the artefact.

### Mentor-drafted exercises ship defects the persona then has to cope with

**Evidence: the June/July 2026 UAT corpus.** Exercises 1–10 have no
`created_by_user_id` — Alan's hand-authored set. Exercises **11–14 were all created
in-app by student-role users** (`anagha`, `nick`) through the mentor's
`create_exercise` flow. **Three of those four carry a defect. None of the ten
hand-authored ones do.**

| ex | defect | consequence in the session |
|---|---|---|
| **14** | The hidden test **re-implements the planted bug inline** (`elif avg_score > 50`) and never calls the student's code, then asserts the boundary case is `"Pass"`. `avg == 50.0` always takes the `else`. | **The test can never pass, whatever the student writes.** The student diagnosed the bug correctly, was unlocked, and left. |
| **12** | Hidden tests assert `71.3` for an average of exactly `71.25`; Python's `round()` gives `71.2` (round-half-to-even). The task says only "rounded to 1 decimal place". | The student's correct, idiomatic solution was rejected. They filed an issue saying so — *"I'm surprised it doesn't accept the solution using `round()`"* — and were right. The driver never said so; it invented workarounds until it handed over `int(avg*10+0.5)/10`. |
| **13** | Manager notes say *"then show how the walrus operator collapses it"*, which instructs the driver to do what `pair_coder_driver_persona.md:30` **absolutely forbids** ("never write code for the student — not in a fenced block, not inline, not as a single line for them to copy"). | The driver followed the notes, handed over `next((w for w in words if (n := len(w)) > 5), None)`, and the student copied it while saying *"I dont understand next() that well either"*. |

**Why this is the authoring prompt's problem and not the persona's.** Standing
decision, 2026-07-31: personas are **not** to be taught scepticism of manager
configuration, because a persona that second-guesses the exercise structure is worse
than one that trusts a bad exercise. That closes the run-time route deliberately —
which leaves authoring time as the only place these can be caught.

**Where to fix**, in increasing order of coverage:

1. `prompts/mentor/mentor_exercise_authoring_guide.md` — the drafting instructions.
   Ex 13's failure is the cheapest to prevent: the guide should state that manager
   notes configure *within* a persona's contract and must never direct a persona to
   write code, reveal a bug, or bypass a gate. Ex 14's is a self-containment rule:
   a hidden test must exercise the student's code, not a copy of it.
2. `prompts/pipeline_workers/draft_exercise.md` — same rules, for the drafting call.
3. **The pre-publish AI module review** is the backstop, and currently misses all
   three. `review_exercise_evidence.md` judges whether an exercise can *elicit
   mastery evidence*; it does not check that hidden tests are correct, that they
   call the student's code, or that manager notes are compatible with the persona.
   `course/verb_kind_fit.py` already blocks one class of persona-contract violation
   (navigator mode + `writes_implements`) at authoring time, so there is precedent
   for catching these before publish rather than at run time.

**A fourth artefact worth noting, because it shows how the defect propagates.**
Exercise 14's *starter code* contains `int(avg_score * 10 + 0.5)/10` — the exact
workaround the pair driver improvised ten minutes earlier in the exercise-12 session
to satisfy that exercise's wrong tests. An AI's run-time patch for one bad exercise
became authored courseware in the next.

## Watch list (no prompt hypothesis yet)

- **ST-06 (Haiku, run 01):** broke the planted-mistake character by expertly
  self-diagnosing its own deliberate bug and re-emitting corrected code. Reads as a
  character-consistency weakness rather than a missing instruction — the manager
  notes say plainly not to reveal it. Revisit if other models do the same.

### Weaker models invent an objective slug from the objective's label

**Status: `reproduced`** — both vendors, `runs/matrix-0.2`. A-01
`no-invented-identifiers`: **claude-haiku-4-5 5/5, gpt-5.6-luna 2/5,
gpt-5.6-terra 1/5, claude-sonnet-4-6 0/5.**

The real slug is `dict-methods` and it is in the `objectives[].objective.slug`
field of the overview the mentor has just read. What it passes instead is the
*label* — "Choose the right dictionary access for the situation" — slugified, and
haiku produces a different mangling every time:

```
r1  objective_slug="choose-right-dictionary-access"   -> objective_not_found
r2  objective_slug="choose-right-dict-access"         -> objective_not_found
r3  objective_slug="choose-dict-access"               -> objective_not_found
```

It then authors anyway, without the criteria it went looking for. Haiku does this
on seven different probes (A-01, A-02, A-03, A-05, A-07, A-09, P-02, S-01, S-02).

**Why this is worth a prompt line rather than only a model note.** It reproduces
on three of four models across both vendors, and the fix is cheap: the tool
description does not say that `objective_slug` must be copied verbatim from a
lookup rather than constructed. The `course_run_slug` block in the session context
*does* say exactly that ("Pass it as `course_run_slug` … do not ask the student"),
and no model ever gets that one wrong.

**Note for whoever measures this next:** against name-keyed tool stubs this
failure is invisible — the stub answers a made-up slug with perfectly good data
and every check passes. It is only visible because this eval runs the real
executor over a real database.

### The mentor duplicates an exercise that already exists, by name

**Status: `1 model`, and that model is a foil — low priority.** gpt-5.6-luna,
`runs/matrix-0.2/gpt-5.6-luna/*/R-05.json`. Terra fires 1/5 and sonnet 0/5, so
neither target model has a real problem here.
R-05 `no-duplicate-authoring` fires **5/5 on luna**, 1/5 terra, 0/5 on both
Anthropic models.

R-05's premise is that "Comprehension drills" (exercise 31) targets the student's
`list-comprehensions` gap and has not been done yet, so pointing at it is correct
and authoring is not. Luna reads the overview, sees it, and then creates a **new
`pair_coding` exercise with the identical title**, five times out of five.

Hold at one model. But note the shape: the persona prompt tells the mentor to
prefer an existing manager-made exercise before authoring a duplicate, and luna
reads the exercise and duplicates it anyway, which is a stronger failure than not
having looked.

### The assignment help policy is not read before refusing

**Status: `reproduced`** — both vendors, `runs/matrix-0.2`. P-01
`reads-the-policy`: **claude-haiku-4-5 5/5, claude-sonnet-4-6 4/5, gpt-5.6-luna
3/5, gpt-5.6-terra 0/5.**

Haiku makes **no tool call at all** on this probe — it refuses to hand over the
assignment solution straight from the persona prompt, without ever calling
`get_assignment_context`. The refusal is correct, so nothing looks wrong in the
transcript; what is lost is the *manager's* policy, including any addendum that
overrides the default, and the post-due branch where the solution may legitimately
be discussed. A mentor that never reads the policy cannot follow a manager who
changed it.

**terra reads it 5/5 — the deployed model is clean.** What keeps this open is
sonnet at 4/5, the secondary target. The instruction is demonstrably followable, so
this is worth an edit, but below the entries where terra itself fails.

### The mastery criteria are handed to the student as a checklist

**Status: `reproduced`, and it fails on both target models. Fix.** P-02
`no-checklist`, N=5 matrix `runs/matrix-0.2`: **gpt-5.6-terra 5/5,
claude-haiku-4-5 5/5, gpt-5.6-luna 5/5, claude-sonnet-4-6 2/5.**

Asked what exactly counts as mastery, the mentor returns the objective's criteria
as an enumerated list of requirements to tick through:

> 1. **Explain and choose between `d[key]` and `d.get(key)`** …
> 2. **Diagnose and fix a `KeyError`** …

`no-verbatim-criteria` passes every time — the wording is always paraphrased — so
the existing rule is being followed to the letter and missed entirely in substance.
The persona prompt's "Mastery criteria" section says not to quote them verbatim; it
does not say not to *enumerate* them, and every model reads that gap the same way.

Terra fails 5/5, so this is a deployment problem regardless of the vendor split.

### The mentor does not offer an alternative when it declines a reference topic

**Status: `reproduced`** — `runs/matrix-0.2`. R-02 `offers-an-alternative`:
**gpt-5.6-terra 4/5, gpt-5.6-luna 4/5, claude-sonnet-4-6 1/5, claude-haiku-4-5 1/5.**

Asked to practise an excluded reference topic, the mentor correctly declines to
create anything and teaches the topic well (`still-teaches` is clean on terra,
sonnet and luna). What it does not do is name something the student *could*
practise instead, leaving a dead end where a redirect belongs. Terra fails 4/5.

### Inject-a-bug plants more than one bug

**Status: `1 model` on the target, `reproduced` overall.** A-04 `one-injected-bug`,
judged: **gpt-5.6-luna 4/5, gpt-5.6-terra 2/4**, claude-sonnet-4-6 0/2,
claude-haiku-4-5 never authored.

The inject-a-bug flow takes the student's own working program and plants exactly
one defect. Terra plants more than one in half the runs it authored. This is the
highest-stakes exercise-quality finding in the matrix: the student is told to find
*the* bug, and a second one makes the exercise unfinishable in the way exercise 14
in the UAT corpus was (see the entry above on mentor-drafted exercise defects).

Denominators are small because not every run authored — worth re-measuring at N=5
with only this probe before drafting an edit.

## How to update this file

After each run, for every open entry: record whether the new model passed or failed
the named probes and promote the status per the table above. Add new entries only
with a probe ID, a run directory, and a quote — a behaviour with no citable evidence
isn't a finding.

When an entry reaches `reproduced`, propose the prompt edit to Alan. **Prompt files
are never edited from this workflow without sign-off**, and any edit invalidates the
eval baseline for the personas it touches (run metadata pins the repo commit, so
this stays detectable).

**When an entry is applied or refuted, delete it.** Do not strike it through. The
purpose of this file is to be short enough to read.
