# Writing effective learning objectives & mastery criteria

**Audience:** course managers setting up a MIRA course. This is the most important
authoring you will do. Learning objectives (LOs) and their mastery criteria (MCs) are the
contract MIRA uses to decide what every student must demonstrate and to judge whether they
have. Every other function — exercise targeting, the student "My Skills" view, the mentor's
guidance, test-out, the manager analytics grid — reads from this contract. Get it right and
the rest works; get it vague and everything downstream inherits the vagueness.

---

## The one thing to understand first

MIRA does not guess whether a student "gets" an objective. It scores each **mastery
criterion** independently against the transcript of what the student actually said and wrote,
and then rolls those per-criterion verdicts up to the objective **deterministically**:

- An objective is **`mastered` only when *every* one of its criteria is demonstrated.**
- A criterion the student never had a chance to demonstrate stays **`not observed`** — and a
  single `not observed` criterion blocks the whole objective from `mastered`, forever.
- The grader sees only the **text** of each criterion — its **label**, which is the whole
  criterion. There are no hidden examples, no second field, and no lecture context. **The words
  you write *are* the rubric.**

Three rules of thumb fall out of this, and they drive everything below:

1. **Every criterion is a gate.** Each MC you add raises the bar for the whole objective.
2. **Untouched is not neutral — it blocks.** If no exercise ever lets a student show a
   criterion, the objective can never be mastered.
3. **Wording is the standard.** Small differences in phrasing change how the criterion is
   graded, because the phrasing is all the grader has.

**One field, one sentence.** A criterion is a single self-contained sentence, and it lives
entirely in the criterion's **label** — there is nothing else to fill in. Everything the grader
needs goes in that one sentence. If you find yourself wanting a second field or a clarifying note
to make the criterion gradeable, the label is under-specified: fix the label.

---

## How to write a single mastery criterion

Use this shape:

> **Student `<verb>` `<specific concept or artifact>` `<explicit condition>`**

For example: *"Student predicts that `t[0] = 1` on a tuple raises `TypeError`."*

### 1. Choose a verb from the controlled vocabulary

The verb tells MIRA **what kind of evidence counts** for that criterion. It is a **structured
field you pick when authoring** (a dropdown next to each criterion), *not* something MIRA guesses
from the wording at grade time. Your label should still *read* naturally as if it led with that
verb — *"Student predicts…"* for a `predicts / traces` criterion — but grading follows the field
you chose, so a label like *"Given a tuple, the student predicts the error"* still grades as
`predicts / traces` when that is the field. Pick one of these eight (pick the one whose depth
matches what you actually want):

| Verb | The student must… | Typical level |
|------|-------------------|---------------|
| **states / defines** | recall a fact or definition **in their own words** | intro recall |
| **writes / implements** | produce working code for a stated task | intro–intermediate |
| **predicts / traces** | say what code will do **before** running it, correctly | any |
| **identifies / locates** | single out the right element **in a provided artifact**, unaided | intro–intermediate |
| **interprets** | read output/data/an error they did not produce and say what it means | any |
| **distinguishes / chooses** | pick between options **and justify** the choice | intermediate |
| **explains / justifies** | give the mechanism or the **why**, not just the what | intermediate–advanced |
| **debugs / corrects** | find and fix an error, **naming the cause** | any |

A few notes on the newer and easily-confused verbs:

- **`identifies / locates`** is recognition *within an artifact you give them* ("identifies the base
  case in this recursive function"). It is distinct from **`states`** (recall with no artifact in
  front of them) and from **`explains`** (which needs the mechanism, not just the pointer). Good for
  office-hours code snippets, broken-code diagnosis, and pair-coding review beats.
- **`interprets`** is reading an artifact the student did *not* author — a traceback, a data table, a
  BLAST hit list — and saying what it means in their own words. It pairs naturally with error
  material and output-analysis tasks.
- **`writes / implements` also covers modifying, extending, and refactoring** working code to a new
  requirement — the student still authors the diff, so it is the same evidence act. Don't drop to a
  literal "extends…" verb for those; use `writes / implements`.

The verb is what scales across levels. "Predict the output of this `if`" (intro) and "predict
whether this object survives a garbage-collection cycle" (advanced) are the *same* assessment
act at different depths.

The verb is also your **tolerance dial.** How strict the evidence has to be is carried by the
verb's fixed standard (see "How MIRA reads your criteria back"), not by extra prose. If you want
to accept looser phrasing, relax the *verb* rather than appending caveats: *"Student names the
cause as the list's mutability"* demands the concept be named, whereas *"Student describes the
cause"* accepts looser articulation. Reach for a different verb — not a second field or a
trailing "accept answers that…" note — when you want to widen what counts.

**Never** lead with an internal-state verb — *understands, knows, is aware of, appreciates, is
comfortable with*. Nothing in a transcript directly demonstrates an internal state, so MIRA
would have to guess, which is exactly the unreliability you want to avoid.

**Need an assessment act the eight don't cover?** (e.g. *proves* a theorem, *designs* a schema,
*analyses* complexity.) You don't have to force it into the table. MIRA judges a verb outside the
controlled set **literally**, by its ordinary meaning — which is reliable *only if you spell out
the bar in the criterion itself*. So write the evidence standard into the text rather than leaning
on the verb to carry it:

- Vague (the verb has to carry an undefined bar): *"Student proves the theorem."*
- Self-contained (the bar is in the text): *"Student proves the theorem, justifying each step
  from the stated axioms with no gaps."*

To get the literal reading, set the verb field to **`literal`** (the last dropdown option). This is
the same "embed the bar" rule as rule 3 below — it just matters more when the verb isn't one MIRA
already has a fixed standard for. The candidate-review screen surfaces two advisory nudges here (not
errors): a **verb/label mismatch** — the field is `literal` but the label reads like a vocabulary
verb, so you probably meant to pick that class — and a **`literal` criterion with no embedded bar**,
where the label names no concrete behavior for MIRA to grade literally. A well-specified `literal`
criterion is fine to keep.

A third nudge, **verb/label conflict**, fires when the verb is a vocabulary class but the label
leads with a *different* one (e.g. verb `states / defines`, label "Student **predicts** the loop
output"). The two are not redundant: the label names the subject matter, the verb fixes the
evidence floor, and nothing downstream reconciles them — the grader applies the verb's standard to
a behavior worded as another class, which silently under- or over-credits the student. This most
often means a label was rewritten without its verb; editing a criterion label now re-selects the
verb automatically when you replace its main verb, so the conflict should only appear on older
criteria or a deliberate pairing. Both mismatch nudges offer a one-click fix that sets the verb to
the class the label implies.

### 2. Make it atomic — one observable behavior

Never join two behaviors with "and"/"or". *"Constructs compound conditions **and** explains
truthiness"* is two criteria; split them. A compound criterion is scored as a single unit, so
a student who shows only half produces an ambiguous verdict.

### 3. Make it binary and self-contained

A reader of the transcript must be able to answer yes/no. Embed any threshold in the text: if
"compound conditions" must include parenthetical grouping, **say so**. Don't refer to outside
context ("as covered in lecture 3") or to other criteria — each criterion is graded alone.

- Good: *"Student predicts that `t[0] = 1` on a tuple raises `TypeError`."*
- Bad: *"Student understands tuples."*

### 4. Make it mastery-shaped, not completion-shaped

MIRA grants `mastered` only on the student's own reasoning, application, or correct code —
**never on hidden tests passing alone**. A criterion that "tests go green" can satisfy
measures *completion*, not mastery. Either phrase it to require visible reasoning ("…and
explains why the fix works"), or accept that it is a completion check and not a mastery
criterion.

---

## How to write the criterion *set* (and the objective)

The set of criteria **is** the operational definition of the objective, because `mastered`
requires all of them. So:

- **Necessary and roughly sufficient.** If a student who did all the criteria still hasn't met
  the objective, the set is incomplete. If any single criterion isn't truly *required*, drop
  it — it's a gate that shouldn't exist.
- **Every criterion must be exercisable.** For each one, be able to name an exercise (existing
  or planned) where a student would naturally demonstrate it. A criterion no exercise ever
  reaches is a permanent mastery blocker. *(This is the highest-leverage, least-obvious rule.)*
  MIRA helps you catch these late: at publish time the readiness surface **warns** (it does not
  block) on any covered objective with a criterion no active exercise targets, so you can add the
  criterion to an exercise's target list or revise the rubric before students hit the wall.
- **Keep it to 2–5 criteria.** More criteria make a strictly harder objective. Don't pad or
  split to hit a number; a simple recall objective may warrant only one — but it must have at
  least one. An objective with **no** criterion is pure narrative with nothing to grade against,
  so MIRA won't let you save one: every objective requires at least one mastery criterion (you
  can clear the list while editing and add new ones, but the save is rejected until one remains).
  The objective is the *scope* a student sees; the criteria are the *assessable signal* — keep
  those two roles separate and give every objective both.
- **Make criteria distinct.** Overlapping criteria double-count and muddy scoring.
- **Don't paraphrase the objective.** A criterion that just restates the label adds no signal.
- **Don't write "does not believe X".** Wrong beliefs are tracked separately in MIRA's
  misconception ledger. Just write the positive criterion; if a student is shaky, MIRA scores
  it partial and records the specific misconception on its own.

Write the objective itself as a scope statement — what the student should be able to do after
this part of the course — and let the criteria define exactly how that's demonstrated. Match
the objective's depth to the material's level (intro / intermediate / advanced) and keep the
criteria at that same level.

## Pitfall checklist

1. **The *understands* trap** — an unassessable internal state. Use an observable verb.
2. **The *and/or* trap** — a compound criterion that grades ambiguously. Split it.
3. **The *over-decomposition* trap** — so many fine criteria that some always go untouched and
   the objective never reaches `mastered`. Consolidate.
4. **The *orphan* trap** — a criterion no exercise touches. Permanent blocker. Cover it or cut
   it. The publish-readiness surface flags these as a (non-blocking) warning per objective.
5. **The *paraphrase* trap** — a criterion that restates the objective. Make it concrete.
6. **The *completion* trap** — a criterion met by passing tests alone. It won't score
   `mastered`. Require visible reasoning, or treat it as completion, not mastery.

---

## How MIRA reads your criteria back

When MIRA grades a session it reads each criterion's **verb field** and applies a fixed
evidence standard. Knowing these makes the difference between a criterion that grades the way
you intended and one that doesn't:

- **states / defines** — the student must articulate it in their own words. Agreeing or
  selecting a correct option is *partial*, not mastery.
- **writes / implements** — the student must author the code themselves. Passing tests support
  correctness but don't, alone, prove the student wrote or understood it.
- **predicts / traces** — the prediction must come **before** the output is revealed. A correct
  statement made *after* seeing the result is confirmation, scored *partial*.
- **identifies / locates** — the student singles out the correct element **unprompted and unaided**.
  Picking correctly only after the persona narrowed the field, or naming the region but not the
  element, is *partial*.
- **interprets** — an own-words reading of the artifact **before** the persona glosses it. Restating
  fragments of the output without its meaning, or reading it correctly only after the persona
  explained part of it, is *partial*.
- **distinguishes / chooses** — the correct choice **plus** a justification grounded in the
  real distinction. A bare choice or a guess is *partial*.
- **explains / justifies** — the **why**/mechanism, not a restatement of the **what**. "Raises
  `TypeError`" alone is *partial*; "raises `TypeError` because tuples are immutable" is mastery.
- **debugs / corrects** — fix the error **and** name its cause. A trial-and-error fix, or
  applying a fix the persona pointed out, is *partial*.
- **any other verb (the literal fallback)** — MIRA reads the label literally: *mastered* when the
  student produces exactly the named behavior as written, *partial* when they engaged with it but
  did not fully produce it. This is why an off-vocabulary verb must spell its own bar into the text.

This is also why the verb matters so much: it's a shared contract. The same verbs mean the
same thing when you *write* a criterion and when MIRA *grades* it.

**The verb also constrains which exercises can demonstrate it.** A criterion can only reach
mastery in a session where the student actually performs its evidence act, so MIRA warns when an
exercise targets a criterion its shape can never satisfy. A `writes / implements` criterion can't
be shown in a talk-only TA office-hours session, and can't be shown in a **navigator**-mode pair
exercise (the AI writes the code there, not the student); a `debugs / corrects` criterion likewise
needs a coding or broken-code exercise, not office hours. The manager exercise form flags these as
non-blocking warnings when you pick target criteria, and the mentor's `create_exercise` tool
rejects the hard misfits outright. Match the exercise kind/mode to the verb.

---

## Worked example — one topic, three levels

The same surface topic (Python tuples) produces very different criteria depending on the
course level. Notice every criterion is atomic, leads with a vocabulary verb, and is checkable.

**Intro** — *Objective: "Use tuples to group related values."*
- Student writes a tuple literal such as `p = (3, 4)`.
- Student reads an element from a tuple by index, e.g. `p[0]`.
- Student states that a tuple groups multiple values into one value.

**Intermediate** — *Objective: "Choose tuples vs lists appropriately."*
- Student distinguishes a tuple from a list and chooses a tuple for a fixed record, justifying
  the choice by immutability.
- Student predicts that `t[0] = 1` on a tuple raises `TypeError`.
- Student writes a function that returns multiple values as a tuple and unpacks them at the
  call site.

**Advanced** — *Objective: "Reason about tuple immutability and hashability."*
- Student explains why a tuple containing a list is not hashable, naming the mutability of the
  contained list as the cause.
- Student predicts whether `d = {(1, [2]): 0}` succeeds, and why.
- Student debugs an "unhashable type" error by replacing the mutable member with an immutable one.

---

## Quick authoring checklist

Before you approve an objective, check each criterion:

- [ ] Leads with a vocabulary verb (not "understands"/"knows").
- [ ] One behavior only — no "and"/"or".
- [ ] Concrete and binary; any threshold is written into the text.
- [ ] Self-contained — no outside references, no pronouns to other criteria.
- [ ] Not a paraphrase of the objective; distinct from its siblings.
- [ ] You can name an exercise where a student would demonstrate it.

And the set as a whole:

- [ ] 2–5 criteria; each one genuinely required for the objective.
- [ ] A student who meets all of them has met the objective.
