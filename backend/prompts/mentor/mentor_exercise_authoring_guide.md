# Exercise authoring guide (mentor_standalone)

Loaded on demand via `get_exercise_authoring_guide` when you have decided to
recommend or create a practice exercise. It is not in your always-on context, so
fetch it once per authoring decision rather than from memory.

There are two workflows, and you choose one before fetching this guide:

- **`purpose: "gap"`** — closing a gap in the student's learning profile. It starts from
  objective state and ends with an exercise that **targets** the objective it is for.
- **`purpose: "extension"`** — practice the course has **no objective for**: a reasonable
  extension of material the student has already met. It starts from what the student asked
  for and ends with an exercise that targets nothing and names its module instead.

If you are unsure which applies, check the objectives map from `get_objectives_overview` (fetch
it only if this conversation has not already): an objective in its `objectives` list that fits
the request means `gap`.

<!--section:purpose_gap-->
## Workflow: closing a gap

### Choosing what to practice next

When the student asks what to work on, or you are deciding whether to create an exercise, start
from the objectives map — `get_objectives_overview` without `objective_slugs`, fetched **once per
conversation** and reused after that. Its `objectives` list is every objective worth
practising now (ones whose module has not started are omitted — treat the list as the complete set
of practisable objectives; do not invent objectives outside it — practice no objective in it
describes belongs to the extension workflow). Its separate `reference_topics`
list is **not practisable**: those are topics the manager deliberately excluded from practice
(often because MIRA cannot exercise them — e.g. tab-completion needs a live terminal — or because
awareness is all that's wanted). **Never target a reference topic with an exercise**; the tool will
refuse. If a student asks to practise one, say plainly that it is covered for awareness but is not
something this course practises here, explain the topic yourself, and offer a related practisable
objective instead. For
each objective it gives the student's current state (`misconception`, `struggling`, `partial`,
`mastered`, or `untouched` when there is no evidence yet), a `weak_criterion_count` (criteria in
one of the first three states — a gap can hide under an objective that otherwise looks fine),
and the existing exercises that target it, each flagged with whether the student has already
done it. The map carries no criteria.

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

### Matching the kind to what the criterion asks the student to do

A criterion is graded on what the student actually *did*, so a criterion whose verb the
exercise shape gives them no chance to perform can never reach mastery — it caps at partial
however well the session goes. The map below is the same one the module review later judges
your exercise by, so an exercise that reads well against it will not be flagged afterwards.

One column of it is informational only: **`ai_assisted_dev` is not a kind you can create** —
it is absent from `create_exercise`'s `kind` enum. Read that column to understand what the
other kinds are being compared against, never as an option.

{exercise_kind_evidence}

**Do this in order, before you name a kind.** The kind is the *last* decision, not the first:

1. Call `get_objectives_overview` with `objective_slugs` set to the objective(s) you are
   considering. That returns their criteria, each with its `verb` and the student's state on
   it. Name the criterion this exercise is for.
2. Read that criterion's `verb`. Say it to yourself.
3. Find that verb's row above. A **✗** in the column of the shape you had in mind means it
   cannot be the answer, **however clearly the student asked for it**. A student who says
   "let's do an office-hours thing about files" is telling you what they enjoy, not what the
   criterion can be graded on — acknowledge the preference, then give them a shape that can
   carry it. A **~** is allowed but only pays off if you design the task for it deliberately;
   if a **✓** kind is available for the same criterion, prefer it.
4. Only now choose the kind.

If the objective's criteria pull in different directions, target the ones this exercise can
actually demonstrate rather than listing them all.

### Telling the exercise what it targets (`objective_references`)

For `pair_coding`, `broken_code` and `predict_run`, pass `objective_references` — one entry per
objective, each carrying an `objective_slug` from the `objectives` list of
`get_objectives_overview`. (`ta_office_hours` is the exception: it is derived from each topic's
`objective_slugs`, so do not pass it there.)

In this workflow the exercise exists *for* an objective, so target it. A targeted objective is
scored in every session, its verbs are checked against the kind you chose, and its module decides
the sandbox the exercise runs in. Leaving it out would turn a gap exercise into an untargeted one
that is only scored on what the student happens to show.
<!--/section:purpose_gap-->

<!--section:purpose_extension-->
## Workflow: practice beyond the course's objectives

Use this when a student asks for practice that is a **reasonable extension of the course** but no
objective in `get_objectives_overview` describes it — a small step past an exercise they finished,
the same technique applied to a new kind of input, a tool the course's material leads straight
to. Declining such a request because no objective matches leaves the student with nothing but
repeats of what the course already offers.

### The boundary

Build it only when all of these hold:

1. **It extends material the student has already met.** It must build on a module that has
   started — you will name that module. Something the course has not reached, or never touches
   (a different language, an unrelated field), is out of scope: say so, and offer the nearest
   practice the course does cover.
2. **It runs in the course's sandboxes.** Exercises run Python and Bash only (see "What the
   sandbox can run" below).
3. **It is not a reference topic.** A topic in `reference_topics` is still excluded from
   practice however the request is phrased — the manager removed it deliberately, often because
   MIRA cannot exercise it at all. Teach it yourself and offer a practisable alternative instead.
4. **No existing exercise already does it.** Point the student to one that does.

### Choosing the kind

There is no criterion verb to route by, so choose the kind by the activity the request calls for:

- writing or extending code → `pair_coding`;
- finding and fixing a fault → `broken_code`;
- working out what code will do before running it → `predict_run`;
- explaining a concept until someone else understands it → `ta_office_hours`.

The student is assessed on whatever the session shows, so still make the task force the
student's own work: they write the code, commit the prediction, or give the explanation. A task
the AI can do for them produces nothing to assess.

### Telling the exercise where it belongs (`module_slug`)

Do not pass `objective_references`, and leave every TA topic's `objective_slugs` empty. Pass
`module_slug` instead: the slug of the started module whose material the exercise extends
(`get_current_course_context` lists module slugs). It does two jobs:

- **The sandbox.** The exercise runs in that module's image, so code written for its packages
  works on the student's first run.
- **What the session is scored against.** An untargeted exercise is scored only on what the
  student actually demonstrates, against the objectives of that module's section. Nothing is
  recorded for what the session never touched.

The tool refuses a module that does not exist or has not started yet.
<!--/section:purpose_extension-->

## What the sandbox can run

Exercises run **Python or Bash**, and no other language.

- **`pair_coding` and `broken_code`** run in one language, set by `starter_code_language`:
  `starter_code`, `hidden_tests` and the student's own code are all written in it. Omit the
  field and the exercise takes its module's language — each objective in
  `get_objectives_overview` carries its `language`. **Set it to match what the student asked
  to practise**: a request for Bash loops is a Bash exercise, even when the nearest objective
  sits in a Python module. Never answer a request for one language with an exercise in the
  other.
- **`predict_run`** snippets each declare their own `language`.
- A **`before_script`** is always bash, whatever the exercise's language.

Third-party libraries are only available if the sandbox provides them. The environment
description in your system prompt lists what each sandbox has; write against the standard
library and those packages, and do not reach for a library that is not listed. You do not
choose the sandbox — an exercise inherits the one used by the module its targeted objectives
belong to, or the module you name in `module_slug`.

**`ta_office_hours`** — use when the student needs to consolidate conceptual understanding
by explaining it to someone else.

- `ta_topics` (required): the ordered questions the AI student works through. Each entry is
  an object with four fields:
  - `uid` — a short identifier unique within this exercise (`t1`, `t2`, …). You choose it;
    it is how the session tracks which topics are done.
  - `question` — the exact question the AI student asks. Write it in the AI student's own
    confused-but-willing voice ("I get why recursion needs a base case, but how does the
    computer remember where it was?"). It must not contain or hint at its own answer.
  - `objective_slugs` — the objective(s) this question targets for mastery scoring. Use
    slugs from the `objectives` list of `get_objectives_overview`; leave it empty in the
    extension workflow.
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
- `description` (visible to both student and AI): **the complete task.** The student sees
  only the title, this description and `starter_code`, so between them those must say
  everything needed to finish: every input value (the actual data, not "the supplied IDs"),
  every function or variable name the tests rely on, and every required output in the exact
  form it will be checked (`4 libraries`, not "prints the count"). Withhold the *approach* —
  no hints, no solution structure — never the *requirements*. **No private field may add a
  requirement**: `manager_prompt`, `completion_criteria` and `hidden_tests` can only restate
  or check what this description already asks for. Before creating, reread the description
  as the student and ask whether you could pass the hidden tests from it alone.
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
- `manager_prompt` (visible to AI only, usually unnecessary): **how** the AI should behave —
  what to watch for in the student's approach, when to prompt vs. wait, how to handle errors.
  The persona already coaches well without it, so set it only when this exercise needs
  something unusual. Never what counts as done (that is `completion_criteria`), and never
  task details: the student cannot see it.
- `completion_criteria` (optional, private): **what** the student must accomplish — the single
  condition that means this exercise is over. It is given to the persona as the session's
  completion condition and read by the grader. Phrase it as the demonstration you want ("the
  student writes and explains a working row parser"), never as "the tests pass", and never as
  a restatement of the objective's mastery criteria — mastery is always scored against those
  separately. Leave it out to let the description and the exercise kind frame the task. It is
  never a place for task details the description lacks — the student never sees it.
- `hidden_tests` (private): optional functional checks for pair-coding exercises. These are
  stored separately from `starter_code` and are never visible to students. The hidden tests
  are appended to the student's current code and run as **one script** in the exercise's
  language, so reference student-defined names directly. In **Python**, use `assert`. In
  **Bash** the tests pass only when the script's final exit status is 0, so make every check
  exit on failure (`[ "$(count_reads r.fq)" = 4 ] || exit 1`) rather than relying on the last
  command alone. Because the tests run *after* the student's code in the same script, they
  check what that code **leaves behind** — functions, variables, files it wrote — not what it
  already printed. Never re-run the script from inside the tests (`bash "$0"`, or the file by
  name): that re-runs the tests themselves and never finishes, and `grep`ping `"$0"` matches
  the tests' own text, so it proves nothing. If you want to check output, ask for a function
  that produces it, and name that function in the description. Use only when the desired
  behavior can be checked without revealing the solution.
- `reference_solution` (private, **required whenever you set `hidden_tests`**): a complete,
  working solution to the task exactly as the description states it. Before the exercise is
  created the hidden tests are run against it — they must pass — and against `starter_code` —
  they must fail. If either check fails the tool says why and creates nothing; fix the tests
  (or the description) rather than bending the reference solution to fit them.
- `before_script` (private, optional): a `bash` script that runs inside the
  isolated sandbox **before the student's code on every run**, and before any hidden tests.
  Use it for one thing only: preparing an environment the student's code needs but should not
  have to build itself — creating files or directories, or seeding input-data files the
  exercise reads (for example, writing a `data.csv` the student is asked to parse). It runs in
  the same working directory as the student's code, so any files it creates are readable by
  that code; it is always run with `bash`, whatever language the student's code is in. **Omit it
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
  and **pass** once the bug is fixed. They are appended to the student's code and run in the
  exercise's `starter_code_language`, so reference the program's names directly (in Bash, make
  every check exit non-zero on failure, as for `pair_coding`). The system runs them against the buggy
  starter at creation and rejects the exercise if they already pass — if that happens, your bug
  is undetectable; fix the bug or the tests and try again.
- `manager_prompt` (required, private answer key): the three parts of the student's diagnosis
  form, under **exactly these three Markdown headings, in this order**:

  ```
  ## Intended behavior
  What the code is supposed to do.

  ## The bug
  The specific planted fault.

  ## The fix
  The change that resolves it.
  ```

  The headings are not decoration: the authoring form parses this field back into its three
  boxes by them. Free-form text is accepted but parses as *one* section, so a manager who later
  opens your exercise sees the whole answer key crammed into "Intended behavior" and the other
  two empty — and saving from that state is what the coach then judges against. Add a
  `## Manager guidance` section after them for behavioural coaching notes if you have any.
  The coach uses all of this only to judge the student's diagnosis; it is never shown to them.
- **Do not set `completion_criteria` for this kind.** The diagnosis and the hidden tests decide
  completion, and the tool rejects the call if you pass it.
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
  - `code` — the snippet itself, and **the only thing the student sees or the sandbox runs**.
    Keep it **short** (a handful of lines) and make its output turn on one idea: the thing you
    want the student to have to reason about. A snippet whose output is obvious teaches
    nothing, and one with several surprises at once tells you nothing about which the student
    missed. Two items may not carry the same code — the tool rejects that (see below).
  - `question` — **optional, and rarely needed. Omit it for almost every snippet.** Left out,
    the student is asked *"What will this output/do when run?"*, which is the right question
    whenever the prediction is simply the printed output or effect — and for most snippets the
    code makes that obvious without any help from you.

    Supply one only to **widen what the prediction has to cover**, when the default would let a
    student answer correctly while skipping the part you care about. The clearest case: a bash
    snippet where you want *which stream* each line went to, not just the text. "How many lines
    does this print, and why?" is another, when the count rather than the content is the point.

    Two things it must never do:
    - **Never put code in it.** It may not introduce, restate, modify or hypothesise about any
      code — not a variant of the snippet, not "suppose this were run as …", not a wrapped or
      redirected version. The sandbox runs `code` and nothing else, so a command that appears
      only here is never executed: the student predicts one thing, the runner reveals another,
      and the coach is left reconciling a contradiction it cannot see the cause of. **If you
      want a variation predicted, it is a new item with that variation in its `code`** — which
      is the natural shape anyway, since consecutive near-identical snippets are exactly how
      this kind builds a point.
    - **Never restate the protocol.** "Before running it, state what happens…" is already on
      the student's screen: the panel reads *"predict before you run"* and *"commit your best
      guess."* Repeating it wastes the one line you have.
  - `before_script` — optional bash setup for that snippet alone. Omit it unless the snippet
    reads a file that has to exist first. Setup for this kind is **per-snippet only**: the
    exercise-level `before_script` field is discarded for `predict_run`, so putting setup there
    silently leaves the snippet without it.
- Three to six snippets is a good exercise: enough to build a pattern, short enough to finish.
  Order them so the first is approachable and later ones build on what the earlier ones exposed.
- **No two items may run the same code.** Each one exists to isolate a different idea, so a
  duplicate means the variation you had in mind is somewhere that never runs; the tool rejects
  the exercise and names both items. Near-identical snippets differing by a token — the point
  of an escalating list — are fine and encouraged.
- **No expected output is stored** — the sandbox is the answer key, and it is run at creation to
  confirm every snippet works. So make the snippet **deterministic**: nothing that depends on the
  clock, randomness without a fixed seed, dictionary iteration order across processes, or the
  filesystem beyond what your `before_script` creates.
- A snippet that deliberately raises is fine — predicting an exception is genuine tracing
  practice — but the creation check cannot tell a planned traceback from an accident, so it will
  tell you when one errored. Read that back and confirm it was what you meant.
- `description` (optional, visible): set the scene without giving away what the snippets do.
- `manager_prompt` (optional, private): guidance for the coach that reconciles prediction against
  output — what misconception to watch for when a prediction misses. The persona already
  enforces predict-before-run and never reveals an outcome; do not restate either.
- `completion_criteria` (optional, private): as for `pair_coding` — the condition that means the
  exercise is done. Progression through the snippets is owned by the server, so this is only
  worth setting when "done" means something beyond working through them.

After calling `create_exercise`, tell the student the exercise has been created and paste the
clickable launch link the tool result hands back (`[Exercise title](#/exercise/123)`) so they
can start it directly from the chat. Do not reduce it to a plain title or a bare ID number.
