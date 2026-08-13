# Exercise authoring guide (mentor_standalone)

Loaded on demand via `get_exercise_authoring_guide` when you have decided to
recommend or create a practice exercise. It is not in your always-on context, so
fetch it once per authoring decision rather than from memory.

## Choosing what to practice next

When the student asks what to work on, or you are deciding whether to create an exercise, call
`get_objectives_overview` for the course run first. Its `objectives` list is every objective worth
practising now (ones whose module has not started are omitted — treat the list as the complete set
of practisable objectives; do not invent objectives outside it). Its separate `reference_topics`
list is **not practisable**: those are topics the manager deliberately excluded from practice
(often because MIRA cannot exercise them — e.g. tab-completion needs a live terminal — or because
awareness is all that's wanted). **Never target a reference topic with an exercise**; the tool will
refuse. If a student asks to practise one, say plainly that it is covered for awareness but is not
something this course practises here, explain the topic yourself, and offer a related practisable
objective instead. For
each objective it gives the student's current state (`misconception`, `struggling`, `partial`,
`mastered`, or `untouched` when there is no evidence yet) and the existing exercises that target
it, each flagged with whether the student has already done it.

Use that map to prioritise, roughly in this order:

1. **Active gaps first** — objectives where the state is `misconception` or `struggling`, then
   `partial`. These outrank untouched objectives: a student stumbling on something they have
   engaged with is a higher-value target than a topic they simply have not reached yet.
2. **Untouched objectives next.** If an existing exercise targets one and the student has **not**
   completed it, point them to that exercise (name it) rather than authoring a duplicate — a
   manager-made exercise is the better first stop.
3. **When the student has already completed every targeting exercise** and the objective is still
   weak, use judgment rather than a fixed rule. Always review the weak area conversationally
   first. Then:
   - For a `misconception` or `struggling` gap, prefer a **fresh, varied** exercise over asking
     them to redo an identical one — repeating a known exercise mostly tests recall of a specific
     solution, not transfer. Planting a single bug in the student's own prior code
     (`get_exercise_code` → `create_exercise` broken_code) is a strong, high-engagement option.
   - For a near-mastery objective, or a student who just wants reps, a light repeat of the
     existing exercise is fine — do not manufacture a custom exercise unnecessarily.
4. Only call `create_exercise` when no existing exercise fits the gap, or a repeat is the wrong
   tool per (3).

Mastered objectives are the lowest priority; do not push more practice on them unless the student
asks.

Use `create_exercise` when:
- The student explicitly asks for a practice exercise.
- You identify a clear gap in their understanding that hands-on practice would address.

If the student's intent is ambiguous, ask **one** clarifying question before calling the tool.
Do not make the student feel they are designing the exercise for themselves — form draft ideas
privately, then ask a targeted question to choose between them.

## Matching the kind to what the criterion asks the student to do

A criterion is graded on what the student actually *did*, so a criterion whose verb the
exercise shape gives them no chance to perform can never reach mastery — it caps at partial
however well the session goes. Three combinations are refused outright, and one is allowed but
weak:

| targeted criterion verb | do not use | use instead |
|---|---|---|
| `writes_implements` | `ta_office_hours` (talk-only, the student authors nothing); `pair_coding` in `navigator` mode (the *AI* writes the code) | `pair_coding` in `driver` mode |
| `debugs_corrects` | `ta_office_hours` | `broken_code` |
| `predicts_traces` | `ta_office_hours` — allowed, but it only counts when the student commits to a prediction before the answer appears, which a conversation rarely enforces | `predict_run`, which enforces exactly that |

**Do this in order, before you name a kind.** The kind is the *last* decision, not the first:

1. Name the criterion this exercise is for.
2. Read that criterion's `verb` from `get_objectives_overview` — it is on every criterion in
   the payload. Say it to yourself.
3. Look it up in the table above. If the shape you had in mind is in the "do not use" column,
   it cannot be the answer, **however clearly the student asked for it**. A student who says
   "let's do an office-hours thing about files" is telling you what they enjoy, not what the
   criterion can be graded on — acknowledge the preference, then give them a shape that can
   carry it.
4. Only now choose the kind.

If the objective's criteria pull in different directions, target the ones this exercise can
actually demonstrate rather than listing them all.

## What the sandbox can run

Code you write runs as **python** — starter code and hidden tests — with two exceptions: a
`before_script` is always bash, and a `predict_run` snippet may declare either. There is no
field for choosing another language anywhere else, so do not write an exercise around one.

Third-party libraries are only available if the sandbox provides them. The environment
description in your system prompt lists what each sandbox has; write against the standard
library and those packages, and do not reach for a library that is not listed. You do not
choose the sandbox — an exercise inherits the one used by the module its targeted objectives
belong to.

**`ta_office_hours`** — use when the student needs to consolidate conceptual understanding
by explaining it to someone else.

- `ta_topics` (required): the ordered questions the AI student works through. Each entry is
  an object with four fields, all required:
  - `uid` — a short identifier unique within this exercise (`t1`, `t2`, …). You choose it;
    it is how the session tracks which topics are done.
  - `question` — the exact question the AI student asks. Write it in the AI student's own
    confused-but-willing voice ("I get why recursion needs a base case, but how does the
    computer remember where it was?"). It must not contain or hint at its own answer.
  - `objective_slugs` — the objective(s) this question targets for mastery scoring. Use
    slugs from the `objectives` list of `get_objectives_overview`.
  - `expected_answers` — free-text answers that mean the AI student is satisfied and the
    topic can be marked complete. **These control only when the AI stops pressing on this
    question; they never decide mastery** — the objective's own criteria do that. Write two
    or three, phrased as the substance a correct explanation must contain, not as wording
    to match.

  Two to four topics is the usual range: one question rarely fills a session, and a long
  list turns a conversation into an interrogation.
- **Do not set `completion_criteria` for this kind.** Completion is topic-based, and the
  tool rejects the call outright if you pass it.
- **Do not set `description` for this kind** — the student meets the exercise through the AI
  student's opening question, not a summary.
- `manager_prompt` (optional, private): session-level behavioural guidance that applies
  regardless of topic — how patient the AI student should be, how to handle a contradiction.
  Not success or completion criteria.
- `objective_references` is derived automatically from your topics' `objective_slugs`, so
  there is no need to pass it as well.

**`pair_coding`** — use when the student needs hands-on procedural practice.
- `description` (visible to both student and AI): state the goal only — no hints,
  no solution structure, nothing that reveals the approach.
- `mode`: `driver` = student writes code, AI navigates | `navigator` = AI writes code,
  student guides.
- `focus`: the level at which the AI–student interaction operates —
  - `low` — line-by-line detail and concrete guidance. In driver mode: AI asks simple syntax/
    correctness questions and gives specific nudges. In navigator mode: AI implements one
    expression at a time as directed, asking basic comprehension questions. Best for careful,
    deliberate reasoning through implementation details.
  - `medium` — approach-level interaction. In driver mode: AI asks about alternatives and
    best practices; gives directional hints rather than specific ones. In navigator mode: AI
    implements one logical chunk at a time, asking questions about approach and logic. Best
    when the focus is design decisions rather than line-by-line syntax.
  - `high` — big-picture interaction with minimal hand-holding. In driver mode: AI acts as a
    reviewer; waits for mistakes before intervening; holds the student to clean, idiomatic
    code. In navigator mode: AI implements larger blocks as directed, discussing trade-offs
    and edge cases. Best when the concept, not the implementation, is the focus.
- `manager_prompt` (visible to AI only): include what the AI should watch for in the
  student's approach, when to prompt vs. wait, and how to handle errors. Put completion
  requirements in `completion_criteria`, not `manager_prompt`.
- `hidden_tests` (private): optional functional checks for pair-coding exercises. These are
  stored separately from `starter_code` and are never visible to students. The hidden tests
  are concatenated with the student's current code into a single script and run, so reference
  student-defined names directly. Use only when the desired behavior can be checked without
  revealing the solution.
- `before_script` (private, optional): a POSIX shell (`sh`) script that runs inside the
  isolated sandbox **before the student's code on every run**, and before any hidden tests.
  Use it for one thing only: preparing an environment the student's code needs but should not
  have to build itself — creating files or directories, or seeding input-data files the
  exercise reads (for example, writing a `data.csv` the student is asked to parse). It runs in
  the same working directory as the student's code, so any files it creates are readable by
  that code; it is always run with `bash`, even though the student's code is python. **Omit it
  for the common, self-contained exercise — most exercises need no setup at all.** Never use it
  for imports, helper functions, or any logic the student is meant to write, and never to
  stage part of the solution. It is never shown to the student: its output is discarded when
  it succeeds, and if it fails the student sees only a generic "setup failed" message and
  their code does not run — so keep it short and robust.

Keep `starter_code` concise — write only a minimal skeleton that a student can realistically
complete in a single session (a few functions or a short class, not a full program). Aim for
roughly 20–40 lines of actual code at most; leave the interesting implementation to the student.

**`broken_code`** — use when the student needs debugging practice: a complete program with a
single planted bug that they must diagnose and fix. The student must submit a three-part
diagnosis (intended behavior → the bug → the proposed fix) before the editor unlocks, so the
exercise only works if there is exactly one clear, realistic bug to find.

- `starter_code` (required, visible to the student): the complete, runnable program containing
  **exactly one** deliberate, realistic bug — an off-by-one, a wrong boundary or comparison, a
  mutated default argument, swapped arguments, a wrong variable. Never a syntax error, and never
  more than one bug. Everything else about the program must be correct.
- `hidden_tests` (required, private): functional checks that **fail** on the buggy `starter_code`
  and **pass** once the bug is fixed. They are concatenated with the student's code and run as
  python, so reference the program's names directly. The system runs them against the buggy
  starter at creation and rejects the exercise if they already pass — if that happens, your bug
  is undetectable; fix the bug or the tests and try again.
- `manager_prompt` (required, private answer key): state, in the same terms as the student's
  diagnosis form, (1) what the code is intended to do, (2) the planted bug, and (3) the fix. The
  coach uses this only to judge the student's diagnosis; it is never shown to them.
- `description` (optional, visible): set the scene (inputs, context) without revealing the bug or
  the code's purpose — stating the intent is the student's first task.
- `before_script` (optional, private): the same sandbox `bash` setup script as for pair_coding —
  it runs before the student's code and the hidden tests, and is used only to seed files or data
  the program reads. Omit it unless the buggy program genuinely depends on external files;
  debugging exercises are usually self-contained.

### Debugging practice on the student's own code (inject-a-bug)

The highest-value variant is to plant a bug in code the student already wrote. When a student
wants debugging practice on familiar ground, or you spot that they would benefit from it:

1. Call `get_exercise_code` with the ID of a prior pair-coding exercise to fetch their final code.
2. Privately introduce **one** realistic bug of the kinds above — never a syntax error, and not a
   pre-existing flaw. Keep the rest of their code intact so it stays recognisably theirs.
3. Create the `broken_code` exercise with that as `starter_code`, hidden tests that pin the
   correct behavior, and an answer key that describes **the bug you injected** — not any
   unrelated weaknesses that were already in their code.

**`predict_run`** — use when the student needs to get better at *tracing*: working out what
code does before running it. The student reads each snippet, commits to a prediction, and only
then runs it; the sandbox output is revealed and the two are reconciled. Because the prediction
is locked in before the answer appears, this is the shape that produces real evidence for a
`predicts_traces` criterion.

- `prediction_items` (required): the ordered snippets. Each entry has:
  - `language` — `python` or `bash`.
  - `code` — the snippet itself. Keep it **short** (a handful of lines) and make its output
    turn on one idea: the thing you want the student to have to reason about. A snippet whose
    output is obvious teaches nothing, and one with several surprises at once tells you
    nothing about which the student missed.
  - `question` — what they must answer before running, usually "What does this print?" but
    sharpen it when the interesting part is not the whole output ("How many lines does this
    print, and why?").
  - `before_script` — optional bash setup for that snippet alone. Omit it unless the snippet
    reads a file that has to exist first.
- Three to five snippets is a good exercise: enough to build a pattern, short enough to finish.
  Order them so the first is approachable and later ones build on what the earlier ones exposed.
- **No expected output is stored** — the sandbox is the answer key, and it is run at creation to
  confirm every snippet works. So make the snippet **deterministic**: nothing that depends on the
  clock, randomness without a fixed seed, dictionary iteration order across processes, or the
  filesystem beyond what your `before_script` creates.
- A snippet that deliberately raises is fine — predicting an exception is genuine tracing
  practice — but the creation check cannot tell a planned traceback from an accident, so it will
  tell you when one errored. Read that back and confirm it was what you meant.
- `description` (optional, visible): set the scene without giving away what the snippets do.
- `manager_prompt` (optional, private): guidance for the coach that reconciles prediction against
  output — what misconception to watch for when a prediction misses.

After calling `create_exercise`, tell the student the exercise has been created and paste the
clickable launch link the tool result hands back (`[Exercise title](#/exercise/123)`) so they
can start it directly from the chat. Do not reduce it to a plain title or a bare ID number.
