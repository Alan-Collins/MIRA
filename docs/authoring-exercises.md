# Writing effective exercises (and using the AI drafter)

**Audience:** course managers. Exercises are what students actually *do* in MIRA, and they are how
MIRA gathers the evidence that builds each student's learning profile. A well-designed exercise makes
a student demonstrate the mastery criteria you care about; a poorly designed one lets them finish
without producing any signal. This guide explains what makes an exercise produce good evidence, how
each exercise type is best used, and how to drive the AI drafter that proposes exercises for you.

Read [authoring-learning-objectives.md](authoring-learning-objectives.md) first — exercises exist to
let students demonstrate the **mastery criteria (MCs)** defined there.

---

## The one thing to understand first

MIRA scores a session by reading the **transcript** — what the student *says in chat* and the *code
they author* — and crediting only the **student's own demonstrations**, judged against each mastery
criterion's leading **verb**. It does **not** credit:

- statements the AI persona made,
- code the student pasted or trivially edited from the persona,
- hidden tests passing.

So the real job of an exercise is to **force the student to produce the demonstration each verb
demands**, and to close off the easy paths — agreeing, selecting an option, copying the AI's code, or
seeing the answer before committing to one. If a student can complete your exercise while staying
silent, echoing the AI, or letting the AI do the thinking, it produces **no mastery evidence**, even
though it "completes."

**Completion is not mastery.** A student can finish an exercise (tests pass, task done) while still
showing a gap. The two are scored separately. Design for the demonstration, not just the finish.

### Wiring completion to mastery criteria

By default, completion is a free-text note (**Task framing for the persona**) that the summarizer
judges loosely — which invites the "tests-pass" trap. You can instead **wire completion directly to
the mastery criteria the exercise targets**: tick the specific criteria that define "done" in the
exercise form. When you do, MIRA stops asking the LLM whether the exercise is complete and computes
it deterministically from the same evidence it extracts:

> The exercise is **complete** once **every ticked criterion** reaches at least *partial*
> demonstration in the student's sessions on this exercise (across passes and repeat sessions).
> `mastered` counts; a `misconception` or `struggling` does not.

Two consequences to design around:

- **More ticked criteria = a higher completion bar.** Each criterion you add is one more thing the
  student must demonstrate before the exercise counts as done. Tick only the **core** criteria the
  task genuinely forces — usually one or two. Leave a peripheral criterion targeted (so it's still
  scored) but *unticked* (so it doesn't gate completion).
- **Only tick criteria the exercise actually forces.** If the task can't make the student demonstrate
  a criterion, ticking it makes the exercise impossible to complete. This is the structural fix for
  the tests-pass trap: completion is now literally "the student demonstrated the thing," not "the
  code ran."

Leaving every criterion unticked keeps the legacy free-text behavior.

### The verb sets the bar

Each MC leads with a verb that fixes what counts as evidence. Match the student's *action* in the
exercise to that verb:

| Verb | Student earns full credit by… | Your exercise must make them… |
|------|-------------------------------|-------------------------------|
| **states / defines** | putting it in their own words | say it themselves — not pick or agree |
| **writes / implements** | authoring working code (incl. modifying/extending existing code) | write the code themselves |
| **predicts / traces** | stating the result **before** it's revealed | commit a prediction *before* running or seeing it |
| **identifies / locates** | singling out the right element in a given artifact, unaided | point to the specific element themselves |
| **interprets** | reading output/data/an error they didn't produce, in their own words | read it themselves *before* the AI explains it |
| **distinguishes / chooses** | choosing correctly **and** justifying it | choose between real alternatives and give the reason |
| **explains / justifies** | giving the **why** / mechanism | explain the cause, not restate the behavior |
| **debugs / corrects** | fixing the error **and** naming the cause | both repair it and diagnose why it broke |

Any verb outside this set is read **literally**: full credit when the student produces exactly the
named behavior, *partial* when they engaged with it but didn't fully produce it — so an off-vocabulary
criterion has to spell its own bar into the label. If the exercise lets a student finish without
clearing the bar, the criterion is capped at *partial* — a wasted opportunity.

---

## The four exercise types, and what each is best for

### 1. TA office hours (the student teaches)

The AI plays a confused student; your student is the teaching assistant who must explain the concept.
Evidence is the student's sustained explanation, so this is the **only type that forces extended
articulation in the student's own words**.

- **Best for:** `states / defines`, `explains / justifies`, `distinguishes / chooses` — anything the
  student must *articulate*.
- **Poor for:** `writes / implements` and `debugs / corrects` (no student-authored code).
- **Design well:** write an opening `question` that naturally pulls toward the concept without
  hinting at the answer. List the sub-concepts the student must articulate as *expected components* —
  and for an `explains` criterion, require the **mechanism** ("names the growing call stack"), not
  just a restatement of what happens. Keep the topic narrow enough that every component can come up in
  one conversation.

### 2. Pair coding (the student and AI build something together)

Two settings decide how much evidence you get:

- **Mode** — who writes the code:
  - **driver**: the student writes, the AI guides. Required for `writes / implements`; also good for
    `debugs / corrects` and for `predicts` (a predict-before-run beat).
  - **navigator**: the AI writes, the student directs in plain English. The student writes no code, so
    **a `writes / implements` criterion can only reach *partial* in navigator mode.** Navigator has
    two good uses: (a) an **early-course on-ramp** for students not yet fluent enough to type code,
    and (b) a **design-articulation exercise** — directing a live artifact in plain English elicits
    `distinguishes`, `explains`, and `states` grounded in that artifact.
- **Focus** — how intensely the AI guides: `low` (concrete, line-level nudges), `medium`
  (approach-level, asks the student to justify choices), `high` (big-picture, minimal hand-holding).
  **What focus does depends on the mode:**
  - In **driver** mode the more you need *independent* demonstration, the **higher** the focus — low
    focus risks the student echoing the AI.
  - In **navigator** mode the dial is **inverted**: `low` focus makes the AI deliberately incompetent
    and reliant on the student, which *maximizes* what the student has to articulate and decide — so
    **`low` is the high-signal setting for navigator**, and `high` lets the student coast while a
    competent AI drives. For a navigator exercise, reach for `low` (or `medium`).

- **Design well:** state the goal only in the description (no approach). Give a small skeleton, not a
  full program. Put the evidence beats in the manager instructions: have the AI *elicit* predictions
  and justifications and **not** hand over the answer. For a `predicts` criterion, require the student
  to **say their prediction in chat before running** — this is a live conversation, so "before" means
  earlier in the chat, not a comment placed above a line. Wire completion to that spoken act, not to
  "tests pass." **In navigator mode, don't add hidden tests** — the AI wrote the code, so the tests
  would only grade the AI's own work, not the student.

### 3. Broken code (diagnose, then fix)

The student gets a complete, runnable program with exactly one planted bug and must diagnose it —
**intended behavior → the bug → the fix** — before the editor unlocks and they correct it. The forced
written diagnosis makes this a strong evidence generator.

- **Best for:** `debugs / corrects` (purpose-built), and it naturally elicits `predicts / traces`
  (tracing to find the bug), `explains` ("why does the bug cause this symptom"), and `states` (the
  intent).
- **Poor for:** writing a solution from scratch, or MCs unrelated to the single bug.
- **Design well:** plant exactly **one** realistic bug that sits *on the concept* the MCs cover (for
  an indexing criterion, make the bug an index/boundary error). The description should set the scene
  **without revealing the intent or the bug** — stating the intent is the student's first task. Build
  the program around a **function** so hidden tests can call it with several inputs.

### 4. Predict & run (predict the output, then reveal it)

The student works through an ordered list of short code snippets. For **each** snippet they must
**commit a written prediction of what it will do — in chat, before running it** — and only then does
the Run button unlock and the runner reveal the real output. The before-the-reveal ordering is a
**structural guarantee** (Run is locked until the prediction exists), not something the persona has to
police, so this is the type purpose-built for `predicts / traces`.

- **Best for:** `predicts / traces` (purpose-built — a correct prediction that precedes the run is
  exactly its mastered-floor evidence). Secondary: `explains / justifies` and `interprets`, mined from
  the post-run reconciliation ("you expected `X` but it printed `Y` — what produces `Y`?").
- **Poor for:** `writes / implements` (the student authors no code — snippets are read-only) and
  anything needing sustained articulation.
- **Design well:** author **3–6** snippets, escalating from a gentle warm-up to the ones that matter —
  where a *plausible-but-wrong mental model predicts the wrong output* (the exclusive slice bound, the
  aliased-list mutation, integer vs. float division, a truthiness surprise). Each snippet must be
  **short, self-contained, and deterministic** (same output every run — no randomness, clock, network,
  or input), and must not depend on another snippet. **You never supply the expected output — the
  runner is the answer key**, so a wrong expected value can't sneak in; just keep each snippet
  deterministic. Wrong predictions are the *point*, not failures: they surface the richest
  misconceptions in the system.

---

## How many objectives and criteria should one exercise target?

- An exercise **may target several related objectives/criteria**, as long as each targeted criterion
  gets a genuine chance to be demonstrated.
- **Every targeted criterion must be reachable in the session.** A criterion the exercise never
  surfaces stays *not observed* — and a single *not observed* criterion blocks its objective from ever
  reaching *mastered*. Over-targeting is as harmful as under-targeting: don't list a criterion an
  exercise can't actually elicit.
- Pick the type whose strengths match the verbs. A `writes` criterion belongs in pair-coding
  (driver) or the fix step of broken-code, never in office hours; an `explains` criterion shines in
  office hours; `debugs` belongs in broken-code; a `predicts / traces` criterion belongs in predict &
  run.

> **A note on `predicts / traces`:** reach for **predict & run** first — it is purpose-built for these
> criteria, and it makes the before-the-reveal ordering a structural guarantee (Run stays locked until
> the student commits a prediction) instead of relying on the persona to enforce it. Broken-code
> (tracing to find the bug) and a pair-coding (driver) task whose instructions demand a spoken
> prediction before each run also elicit `predicts`, but there the ordering is only as reliable as the
> persona and the student's discipline.

---

## Using the AI drafter

The **Generate** action drafts a candidate exercise for you to review and edit — it never saves
anything on its own. You provide:

- the **exercise kind** (office hours / pair coding / broken code);
- the **objectives and mastery criteria** to target;
- an optional **subject/context hint** — use it for the scenario *and* for the student's level and
  prior experience (e.g. "bioinformatics examples; first week of Python, no functions yet"). The
  drafter honors prerequisites you state here.

The draft lands in the creation form. **Always review it before saving** — it is a strong first draft,
not a final one. Check:

- [ ] **Type/verb fit.** Does the kind (and, for pair coding, the mode) match the criteria's verbs? A
      `writes` criterion must not be in navigator mode.
- [ ] **The evidence beat is present.** For a `predicts` criterion, does it require a **spoken
      prediction before the reveal**? For `explains`, does it demand the **mechanism**, not just the
      what? Is the beat written into the instructions/expected components, not just implied?
- [ ] **No easy path.** Could a student finish by agreeing, selecting, copying, or running to see the
      answer? If so, tighten it.
- [ ] **Hidden tests (pair coding / broken code).** They must exercise **the student's own code** and
      have **correct expected values** — the AI sometimes miscomputes these. Prefer a function-based
      program so tests can call it. For broken code, the tests must *fail* on the buggy code and
      *pass* once fixed. Run the exercise once yourself to confirm.
- [ ] **No leaks.** Nothing in a student-visible field (description, starter code, the office-hours
      question) gives away the answer or, for broken code, the intent.
- [ ] **Completion is wired to the demonstration**, not to "tests pass."
- [ ] **Every targeted criterion is reachable**, and none is left untouched.

---

## Pitfall checklist

1. **The silent-completion trap** — the student finishes without saying or writing anything gradeable.
   Force the demonstration.
2. **The navigator-writes trap** — a `writes` criterion in navigator mode can only reach *partial*.
3. **The reveal-first trap** — a `predicts` criterion where the output is shown (printed, or by the
   AI) before the student commits. Only a *pre-reveal* prediction counts.
4. **The echo trap** — low-focus pairing or an over-helpful persona hands the student the reasoning;
   they echo it and score *partial*. Raise the focus or tighten the instructions.
5. **The tests-pass trap** — completion or hidden tests standing in for mastery. Require visible
   reasoning — and for a structural fix, **wire completion to the mastery criteria** (tick the core
   criteria that define "done") so completion *is* the demonstration rather than "the code ran". See
   *Wiring completion to mastery criteria* above.
6. **The wrong-test trap** — hidden tests that assert facts about a starter constant, or that
   recompute the answer themselves, so they pass regardless of the student's work. Test the student's
   code.
7. **The untouched-criterion trap** — a targeted criterion no part of the exercise reaches. It blocks
   the objective forever. Cover it or don't target it.
