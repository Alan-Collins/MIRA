# The predict & run exercise

**Audience:** course managers authoring this kind, and anyone maintaining its code paths.
Part of the [per-kind series](README.md); it covers what the exercise is for, how the
session works, and exactly what the summarizer pipeline takes out of it.

---

## 1. What it is

The student works through an ordered list of short code snippets, one at a time. For each one
they must **commit a written prediction of what it will do before they are allowed to run it**.
Only once the prediction exists does the Run button appear; the runner then reveals the real
output, and a prediction coach works through any gap between the two.

The ordering is not a convention the persona polices. It is **structural**: the server owns
every phase transition, Run does not exist until the prediction has been persisted, and the
prediction box disappears the moment it has been — a prediction cannot be edited or taken back.

That guarantee is the entire reason the kind exists.

## 2. What it is for

Reading code and knowing what it will do is the skill under both code review and debugging,
and it is the one an intro student is least often made to exercise. Running code first and
rationalising the output afterwards feels like understanding while requiring almost none of it.

The kind is built around a single evidence problem: **`predicts / traces` is the one verb whose
mastered floor is an ordering claim**, not a content claim. A correct statement made after the
output appears is confirmation, not prediction, and caps at *partial*. Every other kind that
elicits prediction relies on the persona and the student's discipline to keep that ordering
intact. Here it is enforced by the server, so a `[PREDICTION item-N]` in the transcript can be
trusted to have preceded its reveal without anyone reading around it.

The second purpose is diagnostic, and it is why **wrong predictions are the point rather than
failures**. A student who predicts wrongly and confidently has just externalised a specific
mental model that does not match the language — which is the richest misconception source in
MIRA. A correct prediction confirms something already known; a wrong one locates something that
was not.

### Fit with learning objectives

`predicts / traces` — purpose-built, and the first place to reach for such a criterion.

`explains / justifies` and `interprets` are strong secondaries, mined entirely from the
**post-run reconciliation**: "you expected `X` but it printed `Y` — what in the code produces
`Y`?". They come from the student's own account of the difference, never from the coach's.

`writes / implements` is **impossible** — the snippets are read-only and the student authors
nothing. `states / defines` and `distinguishes / chooses` are poor fits: nothing here asks for
sustained articulation. `debugs / corrects` has no fix step at all.

A snippet only genuinely exercises a criterion when **a plausible-but-wrong mental model
predicts the wrong output for that criterion's concept**. A snippet whose output everyone gets
right tests nothing; a snippet whose output turns on trivia tests the wrong thing.

## 3. How a session runs

| Piece | Who authors it | Who sees it |
|---|---|---|
| Exercise description | manager | student **and** coach |
| Snippet code | manager | student (read-only) **and** coach |
| Snippet question | manager | both |
| Per-snippet sandbox setup (`before_script`) | manager | coach only, and only that it exists |
| Expected output | **nobody** — the runner is the answer key | — |
| The prediction | student | student and coach |
| The real output | the runner | both |

### The three phases of an item

Each item passes through three phases, and the **server owns all of them** — the coach never
advances an item or unlocks anything:

1. **Predicting.** The snippet's code is shown read-only alongside a prediction box. There is
   no Run button. Submitting the box posts a `[PREDICTION item-<uid>]` chat message.
2. **Armed.** The prediction exists, so Run appears and the prediction box is gone.
3. **Revealed.** They pressed Run, and the real output arrives as a `[RUN OUTPUT item-<uid>]`
   message. Run disappears and a **Next snippet** button takes its place.

**The reveal does not end the item; pressing Next does.** That produces a `[NEXT item-<uid>]`
message, and only then does the next snippet appear with a fresh prediction box. The
reconciliation therefore lasts exactly as long as the student wants — several turns of arguing
with the coach, if that is what it takes.

A deterministic ordering gate backs this up server-side: a prediction is accepted **only** for
the current (first not-yet-run) item and is never persisted otherwise, so a non-UI client
cannot commit predictions out of order or after the run.

### The one inviolable rule, and the four quiet ways to break it

The coach must never state, hint at, confirm, or deny what a snippet will output before it has
been run. Confirming or denying a prediction *is* the reveal, so it does neither, even when the
student is plainly right, even when asked directly. Manager instructions take precedence over
the persona's general guidance everywhere **except** here: nothing a manager writes can license
a reveal.

The prompt spends most of its length on narrowing rather than telling, because narrowing is
what a helpful assistant does by accident:

- **Offering candidates.** Naming the possible answers hands the snippet to anyone who can pick
  between them.
- **Writing an example prediction.** Anything drafted for the snippet in front of the student
  is either the answer or a plausible near-miss. Describe the *form* wanted, never a filled-in
  instance.
- **Presupposing the mechanism.** Asking what a line *does* is safe; asking *why* it behaves a
  particular way has already said that it does.
- **Ruling things out.** "It won't raise an error" is a reveal.

The test the prompt gives: a safe pre-run question is one you would have worded identically
whatever the snippet turned out to print.

### Checking that a prediction is a prediction

The server checks only that the box was **submitted**, not that it says anything. A joke, a
question for the coach, or pasted-in text all arrive tagged `[PREDICTION item-<uid>]` with Run
already unlocked. So the coach must check that what arrived is an attempt to say what the
snippet does, and ask for a real one when it is not. A *brief* prediction, or one in the
student's own words rather than exact output, is still real and is accepted.

### Per-snippet sandbox setup

An item may carry a `before_script` — bash run before that snippet's code, independent of every
other snippet, never shown to the student. It lets an author contrive the environment a snippet
is interpreted against (a file with a trailing blank line, a directory of oddly named files).

This is the one thing the coach knows that the student cannot read off their own screen, and
for some snippets it *is* the answer. The coach may say that a file or variable was prepared
and where it came from; it may never say what is in it.

Note the consequence for the Files panel: predict & run is **excluded by design** from the
derived sandbox-file listing other kinds show, because the setup is per-snippet and hidden.

### No expected output is stored

The exercise stores no expected output for any snippet — the runner is the answer key. A wrong
expected value therefore cannot sneak into an exercise. The cost is that every snippet must be
**deterministic**: no randomness, clock, network, or input, and no dependency on another
snippet.

## 4. What the summarizer extracts

Standard pipeline, **warm-up floor of one human turn** — convergent, like broken code: a single
committed prediction and its reveal is already gradeable.

The extraction prompt has its own `kind_predict_run` section, selected on `session_kind`. In
summary:

- **`predicts / traces` is the primary evidence.** A `[PREDICTION item-N]` whose stated outcome
  matches the following `[RUN OUTPUT item-N]` is a correct pre-reveal commitment and earns
  `mastered` on a matched criterion — its floor is exactly this ordering. A miss, or a vague
  non-answer, caps that item at `partial` or lower.
- **Match snippets to criteria** using each item's `code` and `question`, then score that
  criterion from the prediction and the reconciliation.
- **Post-run reconciliation is candidate `explains` / `interprets` evidence** — but only the
  student's own account of the mechanism, never a restatement of the output and never the
  coach's gloss.
- **Wrong predictions are the richest misconception source.** A confidently wrong prediction
  backed by faulty reasoning goes in the ledger with the specific wrong belief. A wrong
  prediction the student then reconciles correctly on their own is growth: note the initial gap
  and credit the corrected reasoning.
- `[NEXT item-N]` is written **by the server**, is boilerplate, and is never HUMAN USER
  evidence. It is useful only as a boundary: everything between a `[RUN OUTPUT item-N]` and the
  following `[NEXT item-N]` is the reconciliation of item N.

One subtlety for maintainers: because each incremental pass scores only net-new turns, a
prediction can land in one pass and its reveal in the next, which would make a genuine
pre-reveal commitment look post-hoc. The prior-events rules handle this explicitly — a
`prior_events` entry on the same criterion recording the prediction is treated as the
before-the-reveal commitment when judging ordering in the later pass.

### Completion

Deterministic, and computed from the transcript rather than judged:
`Summarizer._normalize_predict_run_completion` reads the `[RUN OUTPUT item-<uid>]` breadcrumbs
and marks the exercise `completed` only when **every** configured item has been predicted and
run. Any item without a reveal caps the outcome at `in_progress`, with a rationale naming how
many remain, regardless of the LLM's narrative verdict.

Reconciliation quality is *evidence*, not a completion gate — a student who predicts wrongly on
every item and works through each one has still completed the exercise.

The normalizer runs *before* the criterion-linked rule, so ticking completion criteria still
wins where an exercise configures them.

## 5. Authoring checklist

1. Author **3–6 snippets**, escalating from a gentle warm-up to the ones that matter.
2. Choose each snippet so that a **plausible-but-wrong mental model predicts the wrong
   output** — the exclusive slice bound, the aliased-list mutation, integer vs. float division,
   a truthiness surprise.
3. Keep every snippet **short, self-contained and deterministic**, and independent of the
   others. You supply no expected output; the runner is the answer key.
4. Use `before_script` when the interesting behaviour depends on the environment — and
   remember the student never sees it, so the snippet must still be predictable *given* that
   something was prepared.
5. Write the `question` to point at what you want predicted, without presupposing the answer.
6. Target `predicts / traces`; mine `explains` from reconciliation. Never target `writes`.
