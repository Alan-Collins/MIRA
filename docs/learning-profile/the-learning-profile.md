# The learning profile — what it is and how your course shapes it

**Audience:** course managers (instructors) running a MIRA course. This document explains
MIRA's central data structure — the **learning profile** — so you understand how the things
you author (learning objectives, mastery criteria, exercises) turn into a per-student record
of what each learner has demonstrated, and how that record feeds everything the student and
the mentor see.

It is the companion to [authoring-learning-objectives.md](../authoring/authoring-learning-objectives.md).
That guide tells you **how to phrase** a good criterion; this one tells you **what MIRA does
with it** once a student starts practising. Read that guide for the wording mechanics (the
verb vocabulary, atomicity, the per-verb grading standards); they are referenced but not
repeated here.

---

## 1. What the learning profile is

The learning profile is MIRA's answer to one question, asked continuously for every student:
**"On each thing this course says the student must be able to do, what have they actually
demonstrated — and what is the evidence?"**

It is not a gradebook of scores, and it is not an LLM's holistic impression of a student. It
is a structured, auditable record built from the student's own words and code, scored against
*your* rubric. Every other MIRA feature is a reader of this record:

- The student's **"My Skills"** view (their progress map).
- The **mentor's** guidance (what to coach next, what the student already knows).
- **Test-out** (letting a student exempt an objective they can already do).
- The **manager analytics** surface (where a cohort is stuck).

Because everything reads from it, the quality of the profile is bounded by the quality of what
you author. The profile can only be as clear, as fair, and as complete as the objectives and
criteria it scores against.

---

## 2. The two trees: what you define vs. what the student demonstrates

It helps to picture two parallel structures.

### The authoring tree — what you define

This is your course's contract. You build it once (with MIRA's authoring assistance) and edit
it as the course evolves:

```
course run
  └─ module
       └─ learning objective        (a scope statement: what a student should be able to do)
            └─ mastery criteria      (the rubric: the concrete, checkable demonstrations)
```

A **learning objective (LO)** is a statement of capability. Its **mastery criteria (MCs)** are
the specific, observable behaviours a student must show to have met it. The set of criteria
*is* the operational definition of the objective — see the authoring guide for how to write
them well.

### The profile tree — what the student has demonstrated

This is built automatically, per student, as they work:

```
evidence events       an append-only, immutable log — one entry per observed signal
   ↓ (rolled up)
criterion states      the student's current standing on each individual criterion
   ↓ (rolled up)
objective state       the student's standing on the objective — computed from its criteria
misconception ledger  specific wrong beliefs the student has shown (tracked separately)
learning notes        durable, off-rubric facts (anchors, open questions)
```

**The hierarchy is not copied into the profile.** MIRA does not duplicate your module /
objective / criterion structure into each student's record. Instead the profile stores
evidence tagged to a criterion, and reconstructs the objective- and module-level picture by
joining back to your authoring tree whenever something needs to be displayed. The practical
consequence: **when you edit the authoring tree, the lens through which existing evidence is
read changes too.** (Section 11 covers what to watch for when you edit a live course.)

---

## 3. The unit of truth: per-criterion evidence, rolled up deterministically

This is the single most important mechanic in MIRA, and it drives everything below.

MIRA never decides "this student gets the objective" as a holistic judgement. It scores **each
criterion independently** against the transcript, then computes the objective's status by a
**fixed, deterministic roll-up** of those per-criterion verdicts:

- An objective is **`mastered` only when *every* one of its criteria is `mastered`.**
- A criterion the student never had a chance to show stays **`not observed`** — and a single
  `not observed` criterion holds the whole objective below `mastered`.
- The grader sees only the **text** of each criterion. There is no hidden lecture context and
  no examples beyond what you wrote. **The words of the criterion are the rubric.**

Three rules of thumb follow, and they should govern how you author:

1. **Every criterion is a gate.** Each one you add raises the bar for the whole objective.
2. **Untouched is not neutral — it blocks.** If no exercise ever lets a student demonstrate a
   criterion, the objective can never reach `mastered` for anyone.
3. **Wording is the standard.** The phrasing is all the grader has, so small wording changes
   change how a criterion is scored.

The [authoring guide](../authoring/authoring-learning-objectives.md) expands each of these into concrete
advice. The rest of *this* document explains the machinery that makes them true.

---

## 4. The write path: how a session becomes profile entries

Every time a student finishes an interaction, a background pipeline turns that session into
profile entries. Understanding this path tells you exactly what does and does not count as
evidence.

**Step 1 — A session produces a transcript.** Students practise by interacting with AI
personas in different session kinds (a pair-programming partner, a "broken code" scenario, a
teaching-assistant office-hours roleplay, a mentor chat, a test-out assessor). Each produces a
transcript, plus — for coding kinds — a snapshot of the student's code and the results of any
hidden tests.

**Step 2 — Evidence is extracted against your rubric.** A single structured model call reads
the session and emits one evidence item **per criterion the session actually spoke to**. Two
principles govern what it is allowed to record, and both protect the integrity of the profile:

- **Only the student's own demonstration counts.** The transcript distinguishes the human
  learner from the AI persona. The persona may role-play confusion, explain things, or write
  code — none of that is evidence about the *student*. The student must independently explain,
  apply, correct, or reason for it to count. Agreeing with the persona, or echoing its wording,
  is not mastery.
- **Passing tests are not, by themselves, mastery.** Hidden tests going green is a *completion*
  signal (see §8). It supports that code is correct, but it is not proof the student understood
  or even wrote it. Mastery requires visible reasoning or authored work.

The leading **verb** of each criterion sets the floor for what "mastered" means for it (a
*states* criterion needs articulation in the student's own words; a *predicts* criterion needs
the prediction to come *before* the answer is revealed; an *explains* criterion needs the
*why*, not the *what*; and so on). The full per-verb standard is in the authoring guide — it is
the *same* contract whether you are writing the criterion or MIRA is grading it.

**Step 3 — Evidence is appended to an immutable log.** Each extracted item becomes a permanent
**evidence event** tagged to its criterion. The log is append-only: nothing is ever edited or
deleted. A later session that shows a different picture adds a *new* event; the history stays
intact, which is what makes the profile auditable.

**Step 4 — State is recomputed.** From the event log, MIRA recomputes each criterion's current
state and rolls those up to the objective (§5).

**Incremental scoring.** A long conversation may be scored more than once as it progresses.
Earlier conclusions are fed back to the next pass so it only records genuinely *new* signal and
treats the events as a timeline — a student moving from `struggling` to `partial` to `mastered`
produces a sequence of events, not a contradiction.

---

## 5. The roll-up in detail (the heart of the system)

For each objective, MIRA looks at the state of **every** criterion you defined, treating any
criterion with no evidence as `not observed`, and applies these rules in order:

| Objective becomes… | When… |
|--------------------|-------|
| **`mastered`** | every criterion is `mastered` (and no misconception is open — see §7) |
| **`partial`** | at least one criterion is `mastered` or `partial`, but not all are `mastered` |
| **`struggling`** | criteria were attempted but none reached `partial` |
| **`not observed`** | no criterion has any evidence yet |
| **`misconception`** | an open misconception is linked to the objective (overrides the above) |

A criterion's own state is set by the **latest** evidence about it, with two special rules:

- **Assisted demonstrations are capped at `partial`.** If a student only succeeds with the
  mentor actively walking them through it (a mid-session mentor popup, or a guided exchange in a
  standalone mentor chat), that is recorded but cannot reach `mastered` on its own. It is capped
  at `partial` until the student shows the same thing **unassisted** later. This keeps "the
  mentor explained it and the student repeated it back" from counting as independent mastery.
- **Contradiction after mastery is a regression.** If a student had mastered a criterion and a
  later session shows they have lost it, MIRA records a **regression** (with a timestamp) rather
  than silently flipping the state. Regressions are surfaced prominently so they can be
  followed up.

Alongside the state, each objective carries a **trend** (new / improving / stable / declining /
regression / unknown) — the direction of the most recent change — and timestamps for when mastery
was first reached or a regression occurred. A **regression** (a fall *from* `mastered`) is kept
distinct from an ordinary **declining** (a fall that never reached mastery) because they are acted
on differently. These drive the ordering of what the mentor and analytics surface first.

> **Why this matters for authoring.** Because the roll-up is mechanical, the behaviour you get
> is fully predictable from your criterion set. If students keep landing on `partial` and never
> `mastered`, the cause is almost always a single criterion that no exercise lets them
> demonstrate (so it sits at `not observed` forever) — not a grading quirk. The fix is in your
> authoring, and it is findable.

---

## 6. Mastery is independent per criterion — design the *set* deliberately

Because the objective verdict is a roll-up, the **set** of criteria is the objective's real
definition. Two consequences worth internalising:

- **Adding a criterion strictly raises the bar.** Five criteria mean five gates. Don't pad the
  set to look thorough; each criterion should be genuinely required.
- **Every criterion must be reachable by some exercise.** A criterion no exercise ever surfaces
  is a permanent mastery blocker — the highest-leverage, least-obvious authoring mistake. For
  each criterion you should be able to name an exercise (existing or planned) where a student
  would naturally demonstrate it.

The authoring guide's "Pitfall checklist" and "Quick authoring checklist" are the practical
tools for getting the set right.

---

## 7. The misconception ledger (tracked separately, blocks mastery)

A **misconception** is a specific, observed incorrect belief — for example, "thinks `==`
compares object identity." MIRA records these in their own ledger, *separately* from criterion
scoring, for one important reason: a wrong belief persists across sessions until the student
shows they no longer hold it, whereas a criterion's state is about the latest demonstration.

Key behaviours:

- A misconception is recorded only for a genuine error in the **student's own** reasoning — not
  the persona's role-played confusion, and not mere absence of evidence.
- While a misconception linked to an objective is **open, it blocks that objective from
  `mastered`** — even if every criterion is independently mastered. The objective shows as
  `misconception`.
- It is cleared only by an **explicit resolution**: a later session in which the student
  demonstrates the correct reasoning about that specific belief. Mastering a related criterion
  does **not** silently clear it — MIRA waits for direct evidence that the belief is gone.
- If the same wrong belief reappears after being resolved, it is recorded as a new open
  misconception and blocks the objective again.

For authoring, this is why the guide tells you **not** to write criteria as "does not believe
X." You write the positive criterion; if a student is shaky, MIRA scores the criterion `partial`
and records the specific wrong belief in the ledger on its own. The mentor can see open
misconceptions and is instructed to probe and address them; the test-out assessor re-probes any
that are linked to the objective being tested.

---

## 8. Two axes that are never conflated: mastery vs. completion

MIRA deliberately keeps two different questions apart:

- **Mastery** — did the student *demonstrate the criteria*? This is the rubric-scored axis
  described above. It is the only thing that drives objective state.
- **Completion** — did the student *finish the exercise's task*? For a coding exercise with
  hidden tests, "completed" requires the latest test run to have passed; for a TA office-hours
  session, it requires every expected component of the topic to have been covered.

These are separate on purpose. A student can finish an exercise (tests green) while still
holding a misconception, and a student can demonstrate real mastery without ticking every
completion box. **Completion never promotes an objective to `mastered`.** Keep this in mind
when you author: a criterion that is satisfied merely by tests passing is measuring completion,
not mastery, and will not score `mastered` — phrase it to require visible reasoning, or accept
that it is a completion check.

---

## 9. Off-rubric signal: anchors, open threads, and notes

Not everything useful fits the rubric. The profile has a deliberate escape hatch — durable
**learning notes** — so that signal which does not map to a criterion still has a home:

- **Anchors** — stable, reusable facts about the learner that help future teaching: other
  languages or tools they already know, an analogy that landed, a recurring strength. These are
  course-level, not tied to one objective.
- **Open threads** — questions left unresolved, or topics the student wanted to return to.

These never affect objective state — they don't grade anything. They exist so the mentor can
teach from durable knowledge of the learner ("you already know this from Rust…") and pick up
loose ends the rubric doesn't capture. You don't author these; MIRA accumulates them. They are
worth knowing about because they explain why the mentor sometimes references things that aren't
in your objective list.

---

## 10. How exercises interact with the profile

Exercises are how students generate evidence, but **exercises do not define their own rubric**.
Their relationship to the profile is specific and worth understanding:

- **An exercise targets objectives.** It links to one or more of your objectives, and the
  evidence it produces is scored against *those objectives' criteria*. It cannot invent a
  different standard.
- **An exercise may target a *subset* of an objective's criteria.** When authoring an exercise
  you can narrow it to the specific criteria it is meant to exercise (via the criterion-selector
  tree in the exercise editor). Selecting nothing means the whole objective's rubric is in play.
  This lets you build a focused exercise that drives one or two criteria without being judged
  against the rest of the objective.
- **"Task framing for the persona" is not a rubric.** An exercise has a field (labelled *Task
  framing for the persona* in the UI) that tells the live AI persona what the activity is. It
  shapes the conversation but **does not drive mastery** — it is not scored. Only the targeted
  objectives' criteria are.
- **Per-exercise free-text "success criteria" are deprecated.** Older exercises may carry their
  own free-text criteria; these are no longer used for scoring. The mastery criteria on the
  objective are the single source of truth.

The takeaway: to change what an exercise *assesses*, change the objective's criteria or the
exercise's criterion selection — not the persona framing.

---

## 11. How the profile is read back

Different readers see different, carefully scoped views of the same profile. The
**visibility rule** running through all of them: a criterion can be marked **hidden from the
live personas** (an assessor's private checklist). Hidden criteria still count toward scoring
and still gate mastery, but their text is withheld from students.

- **Student "My Skills" view.** Objectives grouped by module (most recently available first),
  each annotated with the student's rolled-up state, an expandable per-criterion breakdown
  (**visible** criteria only — label and state, never the rubric description), and a
  "can test out" flag (available for any objective not already mastered). The criterion *text*
  is withheld here — it is the assessor's checklist — so students see *which* criteria they have
  and haven't shown, not the exact bar.
- **Mentor view.** The mentor (a teaching aid, not a persona that could leak the rubric to a
  student being assessed) sees **every** criterion including hidden ones, with each one's state,
  plus the active anchors, open threads, and **open misconceptions**. This is how the mentor
  grounds its coaching in what the student specifically has and hasn't demonstrated.
- **Test-out.** When a student tests out of an objective, the assessor only asks them to
  demonstrate the criteria they **haven't already mastered**, and re-probes any open
  misconceptions linked to the objective. Criteria mastered in earlier sessions are not
  re-tested — they stay mastered. The bar is strict: a criterion passes only on an unambiguous,
  high-confidence, independent demonstration. The same deterministic roll-up then decides
  whether the objective flips to `mastered`.
- **Manager analytics.** The manager surface is computed *directly* from these per-objective and
  per-criterion states and the underlying evidence events — there is no separate manager-only LLM
  pass. Deterministic rollups show where a cohort is stuck: per-exercise criterion scoring,
  criterion "bottleneck" ranking (a criterion many students reach `partial` but not `mastered` on
  is a signal that it is ambiguous or under-exercised), coverage gaps (criteria no exercise targets
  or that were never observed), the mastery grid, misconception frequency, regressions, and
  completion-vs-mastery.

### What this means when you edit a live course

Because the profile reads through your authoring tree at display time, edits have immediate,
sometimes non-obvious effects on existing students:

- **Adding a criterion to an objective** can move students who were `mastered` back to
  `partial` — the new criterion starts at `not observed` for everyone, and `mastered` requires
  *all* criteria. This is correct behaviour (you raised the bar), but plan for it.
- **Rewording a criterion** changes the standard it is graded against on the *next* scoring pass.
  Past events keep their original wording in the audit log, but the displayed state re-derives.
- **Removing a criterion** lowers the bar; students may move up.

None of these rewrite history — the evidence log is immutable — but they do change the lens the
log is read through. When in doubt, treat criterion edits on a running course the way you would
treat changing a syllabus mid-term.

---

## 12. Practical summary — the levers you actually control

Everything in the profile traces back to a small number of authoring decisions:

1. **Your criteria are the rubric.** Their wording is the entire grading standard. Make each one
   atomic, binary, self-contained, and led by a vocabulary verb (see the
   [authoring guide](../authoring/authoring-learning-objectives.md)).
2. **The criterion *set* is the objective.** `mastered` means *all* criteria. Keep the set
   necessary and sufficient (2–5 criteria), and make sure an exercise reaches every one.
3. **Exercises generate evidence; they don't set the bar.** Target objectives, optionally narrow
   to specific criteria, and remember persona task-framing is not scored.
4. **Mastery is demonstration, not completion.** Tests passing is a completion signal, never
   mastery on its own.
5. **Wrong beliefs are tracked separately and block mastery** until the student demonstrably
   gives them up — so write positive criteria, not "does not believe X."
6. **Editing a live course re-reads existing evidence through the new rubric.** Adding a
   criterion can demote `mastered` students to `partial`; that is the system working as intended.

Get the objectives and criteria right and the entire profile — the student's map, the mentor's
coaching, test-out, and your analytics — inherits that clarity. Get them vague and everything
downstream inherits the vagueness.
