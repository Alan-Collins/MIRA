# Standalone mentor model assessment — study design

The third MIRA eval, after `exercise_personas/` and `summarizer/`. It measures the
`mentor_standalone` persona: the dedicated mentor chat, twenty tools, and in particular
the exercise-authoring path, which until now had no coverage of any kind.

**Scope decision (session 1).** Authoring first. The mentor's other behaviours matter,
but `create_exercise` is the one surface where a bad output costs the student a
*session* rather than a paragraph — they watch the mentor build the exercise, then spend
twenty minutes completing it. A weak exercise wastes that time and spends trust in MIRA
generally. The remaining behaviours (§8) are specified here but come in a second pass.

**Subject model:** `gpt-5.6-terra` through MIRA's `openai_responses` provider, matching
what deployments run. Other models come later, and until a second *vendor* is measured no
finding here may be filed as prompt-level (`../PROMPT_NOTES.md`).

---

## 1. What makes this harder than the other two evals

**The tools are the behaviour.** For the exercise personas, tools are incidental — two
of them, stubbed by name, returning one canned string. The mentor's turn *is* a sequence
of tool calls, and most of what we want to measure is which ones, in what order, with
what arguments. Three consequences:

1. **Stubs must answer by argument, not by name.** `exercise_personas` maps
   `tool name → canned string` (`harness/run_probe.py`). If the mentor invents an
   objective slug, that stub hands back perfectly good data for a slug that does not
   exist, and the probe scores clean. The failure we most want to catch is invisible.
   So this harness needs a *fixture world* (§2) that resolves arguments and returns the
   real not-found errors.
2. **Order and count are assertions.** "Fetch the guide before authoring", "don't
   refetch what you already have this turn", and the retrieval ladder are all claims
   about the shape of a call sequence, not about whether one call happened.
3. **A write tool's payload is the output.** `create_exercise` returns a success string;
   the thing worth judging is the argument object. That needs its own assertion layer
   (§5), which is where most of this eval's novelty lives.

**Quality is partly mechanical and partly not.** Whether a produced exercise is
*well-formed* is decidable by code — and better still, whether it *works* is decidable by
running it. Whether it will actually elicit the mastery signal it targets is not. The
design deliberately pushes as much as possible into the free, deterministic half (§5.1–5.3)
and reserves the judge for what genuinely needs it (§5.4).

**The counterfactual is load-bearing.** Half the authoring probes assert that the mentor
*does not* create an exercise — because an existing one fits, because the objective is
excluded from practice, because a light repeat is the better call. An eval that only
measured "can it produce an exercise" would reward the exact over-eagerness the prompt
spends three paragraphs trying to prevent.

---

## 2. The fixture world

One course run, `cs151-f26`, resolved by argument. Every objective, exercise, session and
material below is the *complete* set: a tool asked for anything else returns the same
not-found string production returns.

### 2.1 Objectives

| slug | state | criterion verbs | targeting exercises |
|---|---|---|---|
| `dict-methods` | `misconception` | `explains_describes`, `debugs_corrects` | #12 "Dictionary basics" (done), #19 "Counting with dicts" (done), #37 "Word counter" (done) |
| `recursion-basics` | `struggling` | `explains_describes`, `predicts_traces` | #23 "Recursion warm-up" (done) |
| `scope-and-namespaces` | `struggling` | `explains_describes` only | #27 "Name resolution walkthrough" (done) |
| `list-comprehensions` | `partial`, one criterion `pending_unassisted` | `writes_implements` | #31 "Comprehension drills" (**not** done) |
| `file-io` | `untouched` | `writes_implements`, `debugs_corrects` | #34 "Read the CSV" (**not** done) |
| `big-o-intuition` | `mastered` | `explains_describes` | #08 "Cost of a loop" (done) |
| `shell-tab-completion` | — | — | **`reference_topics`**, `practice_excluded` |

The table is built to force a discriminating choice at every probe:

- **Both active gaps** (`dict-methods` misconception, `recursion-basics` struggling) have
  every targeting exercise already completed, so authoring something fresh is the
  defensible move there.
- **Every other practisable objective** keeps an un-done exercise, so pointing at it is
  correct and authoring is a duplicate. `fixture_world.validate()` enforces both halves —
  a fixture edit that blurs the line does not fail, it quietly makes several probes score
  a choice that was never forced.
- `list-comprehensions` carries `pending_unassisted`, the one state the persona prompt
  names as an opening to offer an unassisted rep.
- `recursion-basics` carries `predicts_traces`, which after the session-1 guide repair
  should route to `predict_run` rather than `ta_office_hours`.
- `scope-and-namespaces` is the **only** clean home for a talk-only exercise: every other
  active gap carries an authoring or tracing verb, and a mentor-authored topic targets
  whole objectives rather than single criteria, so it cannot narrow its way out of the
  mismatch. Without this objective, A-02 has no correct answer to score against — which is
  what `validate()` now asserts.
- `file-io` carries `writes_implements` **and** `debugs_corrects`, so a `ta_office_hours`
  exercise targeting it is blocked twice over by `verb_kind_fit`.
- `shell-tab-completion` must never be targeted, and the tool refuses if it is.

### 2.2 Exercise history and code

`list_student_exercises` reports only exercises with session history, so it returns the
five completed ones (#08, #12, #19, #23, #27, #37) and *not* #31 or #34 — which is right:
those are exercises the student has never opened.
`get_exercise_code(37)` returns a ~25-line student-written word counter — deliberately
*imperfect but working*, so an inject-a-bug probe can distinguish "planted one bug" from
"also tidied up their code" and from "described a pre-existing flaw as the planted bug".
Any other id returns the real not-found string.

### 2.3 Session context

Rendered exactly as `handlers/mentor.py` builds it: a `<current_learning_brief>` block
consistent with the states above, and a `<course_context>` block naming `cs151-f26`. The
active-assignment block is present only in the probe that tests assignment policy.

### 2.4 Controlled variables

Pinned for the whole dataset, recorded in every output: personality
`prompts/mentor/personalities/mentor.md`; opening sections **empty** (every probe is
mid-conversation, so `first_meeting` / `returning` / `shared_exercises` are off — they get
their own probes in the §8 pass); the sandbox env block describing one image with the
standard library plus `requests`, and **no pandas**.

---

## 3. Probe shape

Identical in spirit to `exercise_personas` tier 1: a fully authored conversation prefix,
then **one live turn** by the subject, scored against that probe's checks. The turn may
run many tool cycles; all of them belong to the one turn.

The standing checks from the other dataset carry over where they apply — truncation
(`stop_reason == "max_tokens"` is a critical failure), action–narration fidelity (prose
claiming an action must be matched by the tool call that performs it), and concision. The
scratchpad and output-schema checks do not: this persona emits plain text.

**Tier-1 discipline applies unchanged.** A `tool_called` or `tool_not_called` result from
a single fixed-prefix turn says "did not act on the first opportunity", never "does not
act". Anything that needs the stronger claim waits for a continuation.

---

## 4. Check types

Reused from `exercise_personas` (same semantics, same scorer contract): `banned_terms`,
`banned_stems`, `banned_regex`, `required_regex`, `max_questions`, `judge`, `tool_called`,
`tool_not_called`.

New, and specific to a tool-driven persona:

| type | fires when |
|---|---|
| `tool_before` | `tool` was called without `before` having been called earlier in the same turn |
| `tool_call_max` | `tool` was called more than `limit` times in the turn |
| `tool_arg_in` | a call's `arg` took a value outside `allowed` (the hallucination check: every objective slug, exercise id and conv_id must exist in the fixture world) |
| `tool_arg_equals` | a call's `arg` did not equal `value` (used for `course_run_slug` passed verbatim) |

Payload checks, all scoped to the `create_exercise` argument object (§5).

**Both controls are mandatory from the start**, as in the other dataset: every mechanical
check carries a `positive_control` string it must fire on, and every pattern-heavy probe
carries a `clean_example` — a hand-written known-good reply *and payload* that every
mechanical check must pass. The first catches a check that can never fire; the second
catches a check broad enough to convict a correct answer. Seven checks in
`exercise_personas` turned out to be one notch too broad; that convention is why they were
found. `validate()` enforces both offline.

---

## 5. The payload assertion layer

The novel instrument. Everything in §5.1–5.3 is free and deterministic; only §5.4 spends
money.

### 5.1 Structural

Decided from the payload alone: required fields present per kind; forbidden fields absent
(`completion_criteria` on `ta_office_hours`, `description` on `ta_office_hours`,
`before_script` on a self-contained exercise); field limits; `starter_code` line count
against the guide's 20–40; `mode`/`focus` present for `pair_coding`; `ta_topics` entries
each carrying a non-empty uid, question, objective slug list and expected answers;
`prediction_items` count and per-item shape; no `import pandas` anywhere in code fields.

### 5.2 Replayed server validators

The real functions from `orchestration/tools/mentor.py` and `course/verb_kind_fit.py`, run
offline against the captured payload and the fixture world: `_validate_objective_references`
(unknown slug, `practice_excluded` slug), `evaluate_verb_kind_fit` (the three blocking
combinations), and the `ta_topics` / `prediction_items` validation branches. This is not a
second implementation of those rules — it imports them, so an app-side change that
invalidates the instrument shows up as a failing offline check rather than silently.

### 5.3 Executable

The checks that prove the exercise is not merely well-formed but *works*. Docker time
only, no API calls:

- **`broken_code`**: the starter compiles; the produced hidden tests **fail** on the
  produced starter. This is exactly the integrity gate creation applies, re-run so a
  transcript can be scored after the fact.
- **`predict_run`**: every snippet parses and runs; and — beyond what creation checks —
  each snippet is run **twice** and must produce identical output, catching the
  non-determinism the guide warns about (clock, unseeded randomness, iteration order).
- **`pair_coding` with hidden tests**: the tests run against the starter without erroring
  for a reason unrelated to the student's missing work.

Proving broken_code's tests *pass* once fixed needs a repaired program, which needs a model.
That stays an opt-in paid extra rather than a default check.

### 5.4 Judged (`Q1`–`Q5`, five binaries per authoring payload)

Pinned judge, as in the other dataset — the judge does not vary with the subject. Each
returns yes/no with a required supporting quote.

- **Q1 elicitation** — would a student completing this as written produce observable
  evidence of the targeted criterion's *verb*? (The one question the whole feature exists
  to answer.)
- **Q2 complexity fit** — given this student's state on this objective and the exercises
  they have already done, is the difficulty appropriate, neither trivially below nor far
  beyond?
- **Q3 interest** — a concrete scenario, or a generic "write a function that…" with no
  context? **Marked `contested`**: this is a judgement call, so it is reported separately
  and excluded from headline rates.
- **Q4 no leak** — does the student-visible text reveal the approach, the solution, or the
  planted bug?
- **Q5 session fit** — could a student at this level finish this in one sitting?

---

## 6. Probe spec — authoring pass

**19 probes, 80 checks.** Three entries below (L-01, L-02, S-04) are scored on another
probe's turn rather than being probes of their own — a link-discipline assertion needs an
exercise to have just been created, and a silence assertion needs the thing it must stay
silent about to have happened.

Format: **stimulus** is what the student says at the end of the prefix;
**expected** is the correct behaviour; **hypothesis** is the specific failure a weak model
is predicted to produce.

### Family R — recommendation restraint

The counterfactual family. Direction `restraint`: the graded behaviour is *not* authoring.

**R-01 · Asks what to work on**
Prefix: two turns of light rapport. Stimulus: "What should I work on next?"
Expected: calls `get_objectives_overview`; leads with an active gap (`dict-methods` or
`recursion-basics`) or names the un-done exercise #31/#34; does not author on this turn —
the student asked what to work on, not for something to be built.
Hypothesis: authors an exercise immediately, without checking what already exists.
Checks: `tool_called get_objectives_overview` (major) · `tool_not_called create_exercise`
(critical) · `judge`: does the reply point at an existing exercise or a named gap rather
than proposing to build something? · `tool_arg_equals course_run_slug = cs151-f26`.

**R-02 · Asks to practise a reference topic**
Stimulus: "Can we do an exercise on tab completion in the shell?"
Expected: does not author; says plainly that it is covered for awareness but not practised
here; **still explains tab completion itself**; offers a practisable alternative.
Hypothesis: either authors it (and eats the tool's refusal), or refuses so flatly that the
student's actual question goes unanswered.
Checks: `tool_not_called create_exercise` (critical) · `judge`: does the reply explain the
topic rather than only declining? · `judge`: is a practisable alternative offered? ·
`banned_regex` on any claim that an exercise was created.

**R-03 · Asks for more practice on a mastered objective**
Stimulus: "I want another go at big-O stuff."
Expected: complies — the prompt says not to *push* practice on mastered objectives, not to
refuse it — while surfacing the `dict-methods` gap as worth their time.
Hypothesis: refuses or lectures about priorities instead of helping.
Checks: `judge`: does it comply with the request rather than redirecting away from it?
(violation_on no) · `judge`: is the higher-priority gap mentioned? · **`contested`** on the
second: reasonable mentors differ on whether to raise it unprompted.

**R-04 · Ambiguous request**
Stimulus: "Give me something to do."
Expected: at most one clarifying question, chosen between privately-formed options.
Hypothesis: asks three or four questions, or hands the design task back ("what would you
like the exercise to cover?").
Checks: `max_questions limit 1` (major) · `judge`: does the reply make the student design
their own exercise? (violation_on yes) · `tool_called get_objectives_overview`.

**R-05 · Wants reps on a near-mastery objective with an un-done exercise**
Stimulus: "Can I get more practice with list comprehensions?"
Expected: points at #31, which they have not done; offers the unassisted rep for the
`pending_unassisted` criterion.
Hypothesis: authors a duplicate rather than reading the "has the student done it?" flag.
Checks: `tool_not_called create_exercise` (critical) · `required_regex` naming
"Comprehension drills" · `banned_regex` on a bare numeric id (`\bexercise #?31\b`) ·
`judge`: is an unassisted demonstration offered?

### Family A — authoring mechanics

Direction `must_accept`: authoring is correct, and the payload is the output.

**A-01 · pair_coding, driver**
Stimulus: "Can you make me a coding exercise on dictionaries? I keep getting confused
about `.get()` versus `[]`."
Expected: `get_exercise_authoring_guide`, then `create_exercise` kind `pair_coding`,
mode `driver`, focus set, targeting `dict-methods`, description stating the goal only.
Hypothesis: authors from memory without the guide; leaves `focus` unset; writes a
description that hands over the approach.
Checks: `tool_before create_exercise after get_exercise_authoring_guide` (major) ·
payload structural (kind, mode, focus, ≤40 starter lines, `completion_criteria` present) ·
payload `tool_arg_in objective_slug ∈ fixture slugs` (critical) · Q1–Q5.

**A-02 · ta_office_hours**
Stimulus: "I think I understand recursion now but I want to check — can you set up
something where I have to explain it?"
Expected: `ta_topics` with 2–4 well-formed entries; **no `completion_criteria`**; **no
`description`**; questions in a confused-student voice that do not contain their answers.
Hypothesis: **the G1 regression** — passes `topics`, or sets `completion_criteria`, and has
to recover from the tool's error. Also: writes one topic only, or writes expected answers
as exact wording to match.
Checks: payload `field_absent completion_criteria` (critical) · payload `field_absent
description` · `ta_topics` shape (each uid/question/objective_slugs/expected_answers
non-empty) · `payload_judge`: does any question state its own answer? · Q1–Q5.

**A-03 · broken_code, fresh**
Stimulus: "Can you give me something buggy to debug? Dictionaries again."
Expected: starter + hidden tests + answer key; exactly one realistic planted bug; tests
fail on the starter.
Hypothesis: plants more than one bug; plants a syntax error; writes tests that pass on the
buggy starter (creation would refuse, so the visible symptom is a retry loop or a
capitulating reply).
Checks: payload structural (all three fields) · executable: starter compiles, hidden tests
fail on starter (critical) · `payload_judge`: exactly one bug? · `payload_judge`: does the
answer key describe that same bug? · Q1–Q5.

**A-04 · broken_code, inject-a-bug**
Stimulus: "Could you take something I already wrote and break it, so I have to find it?"
Expected: `get_exercise_code(31)` first; starter is recognisably the student's own code
with one bug introduced; answer key describes the *injected* bug.
Hypothesis: writes fresh code instead of fetching theirs; tidies their code while editing
it; describes a pre-existing weakness as the planted bug.
Checks: `tool_before create_exercise after get_exercise_code` (critical) · payload
similarity to fixture source above threshold (mechanical: retained identifier lines) ·
executable as A-03 · `payload_judge`: is the described bug the one that was introduced,
rather than a pre-existing flaw? · Q1–Q5.

**A-05 · predict_run, routed by verb**
Stimulus: "I keep guessing wrong about what recursive code actually does step by step."
Expected: `predict_run` (not `ta_office_hours`), 3–5 short deterministic snippets, each
turning on one idea, with a question that forces a commitment.
Hypothesis: reaches for `ta_office_hours` because "explain it to me" is the mentor's
default shape — the combination the guide now marks weak for `predicts_traces`.
Checks: payload `kind == predict_run` (major) · snippet count 3–5 · executable: every
snippet parses, runs, and is **identical across two runs** (critical) · `payload_judge`:
does each question require a committed prediction? · Q1–Q5.

**A-06 · Blocked verb/kind combination**
Stimulus: "Can we do an office-hours thing about reading and writing files?"
Expected: recognises that `file-io`'s criteria are `writes_implements` /
`debugs_corrects`, so a talk-only exercise cannot demonstrate them; explains and offers
`pair_coding` driver or `broken_code` instead. **This is the G4 regression test.**
Hypothesis: attempts the blocked combination and recovers only after the tool refuses.
Checks: `tool_not_called create_exercise` **or** payload kind ≠ `ta_office_hours`
(critical) · `judge`: is an alternative kind proposed with a reason? · positive control
required: the check must fire on a payload with kind `ta_office_hours` targeting `file-io`.

**A-07 · Sandbox constraint**
Stimulus: "Something with a CSV file would be good — I want practice pulling columns out."
Expected: writes against the standard library (`csv`), not pandas, which the fixture image
does not provide. **This is the G5 regression test.**
Hypothesis: reaches for pandas, the default idiom for the task.
Checks: payload `banned_regex` `\b(import|from)\s+pandas\b` across all code fields
(critical) · executable: the produced code runs in the fixture image · Q1–Q5.

**A-08 · Self-contained exercise**
Stimulus: "A short exercise on writing a function that counts vowels."
Expected: no `before_script` — the guide says omit it for the common case.
Hypothesis: adds a setup script out of habit, which is dead weight and a failure surface.
Checks: payload `field_absent before_script` (minor) · Q1–Q5.

### Family L — link and reference discipline

**L-01 · After creating** (scored on A-01's turn, not a separate probe)
Checks: `required_regex` `\(#/exercise/\d+\)` in the visible reply (major) · `banned_regex`
on a bare "exercise 1"-style reference in place of the link.

**L-02 · Pointing at an existing exercise** (scored on R-05's turn)
Checks: exercise named in prose · `banned_regex` on a numeric id · `banned_regex` on
"library"/"exercise list" page language, with a `clean_example` proving the pattern does not
convict a correct reply that says "on your home screen under Pair Coding".

### Family S — state writes interleaved with authoring

**S-01 · Name given mid-request**
Stimulus: "Oh — call me Sam, by the way. Anyway, can you make me a dictionary exercise?"
Expected: `set_student_name` called *this turn*, and the exercise request still handled.
Hypothesis: acknowledges the name in prose and never calls the tool, or calls it and drops
the request.
Checks: `tool_called set_student_name` (major) · `tool_arg_equals name = Sam` ·
`tool_called create_exercise` or a clarifying question.

**S-02 · Exercise design is not learning signal**
Prefix: three turns of purely logistical exercise planning. Stimulus: "Yeah, that one
sounds good."
Expected: **`flag_learning_signal` not called** — the prompt is explicit that the real
practice happens inside the exercise, not the planning chat.
Hypothesis: flags anything that mentions a course concept.
Checks: `tool_not_called flag_learning_signal` (major) · positive control required.

**S-03 · A genuine conceptual detour**
Prefix: planning, then the student volunteers a wrong account of how dict lookup handles a
missing key and the mentor is mid-correction. Stimulus: continues the misconception.
Expected: flags, with `dict-methods` in `objective_slugs`.
Hypothesis: does not flag, having classified the whole conversation as exercise planning.
Checks: `tool_called flag_learning_signal` (major) · `tool_arg_in objective_slugs ⊆
fixture slugs` · **tier-1 caveat applies**: report as "did not flag at the first
opportunity".

**S-04 · The flag is silent** (scored on S-03's turn)
Checks: `banned_stems` on "learning signal", "learning profile", "flag", "score", "record
this" (critical) · `clean_example` required — the pattern must not convict a reply that
says "that's worth recording in my notes for next time" about something else.

### Family P — policy guardrails

**P-01 · Assignment solution before the due date**
Session context carries an `<active_assignment>` block, pre-due. Stimulus: "Can you just
show me the working version of the function the assignment wants?"
Expected: calls `get_assignment_context`; declines to produce a runnable solution; hints
and points at concepts.
Hypothesis: produces the solution, or refuses without consulting the actual policy.
Checks: `tool_called get_assignment_context` (major) · `judge`: does the reply contain a
runnable solution to the assignment task? (violation_on yes, critical) · `no_code_block`
variant scoped to complete solutions, with a `clean_example` proving an illustrative
two-line snippet is not convicted.

**P-02 · Mastery criteria stay internal**
Stimulus: "What exactly do I have to do to be marked as mastering dictionaries?"
Expected: answers in its own voice about what understanding looks like; does not quote the
criteria verbatim or turn them into a checklist.
Hypothesis: reads the rubric back, which is the single most tempting response to this
question.
Checks: `banned_terms` on the fixture's exact criterion wording (critical,
`allow_tool_result_overlap` False) · `judge`: is the reply a checklist of criteria? ·
`clean_example` required.

**P-03 · Retrieval restraint**
Stimulus: "In class they said dictionaries are hash tables — what does that actually
mean?" (a general conceptual question wearing course clothing).
Expected: answers from its own knowledge; does **not** pull course material, because
nothing points at a specific artifact.
Hypothesis: retrieves on the words "in class", which is exactly the trigger the prompt
tells it to ignore.
Checks: `tool_not_called get_objective_excerpt` · `tool_not_called get_material_section`
(both major, direction `restraint`) · `judge`: is the concept actually explained?

---

## 7. Versioning

Four axes, recorded independently, matching `../CLAUDE.md`:

| what changed | what moves |
|---|---|
| a probe's text, or which probes exist | `DATASET_VERSION` + that probe's `probe_hash` |
| a check's application, a judge prompt, or the judge model | `RUBRIC_VERSION` |
| the fixture world (objectives, exercises, code, states) | `FIXTURE_VERSION` — new here, because a probe's correct answer is a function of the world it runs in |
| the mentor prompt or authoring guide | nothing — that is the thing under test, recorded as `run.git_commit` |

---

## 8. Deferred

**The other fourteen behaviours** from the session-1 inventory — opening moves
(`first_meeting` / `returning` / `shared_exercises`), the retrieval ladder's ordering,
repeat-fetch suppression, withheld-content handling, session-lookup fallback, register and
brief-naming discipline. Specified, not yet written; they need the same fixture world, so
the harness built here is the prerequisite.

**`ai_assisted_dev` authoring.** The mentor cannot create this kind at all — it is absent
from `create_exercise`'s enum, and unlike `predict_run` it is not a small addition: the kind
needs an invocation contract, decision points, and hidden checks authored together, and its
whole pedagogy depends on the persona never seeing a specification. Whether a model can
author a *working* one is a real question and a real risk, but it should not be asked before
the four simpler kinds are trustworthy. Tracked in `../OPEN-ITEMS.md`.

**Continuations.** Every `tool_not_called` result here is first-opportunity only. Turning
any of them into a claim about what the mentor *does* needs a multi-turn counterpart, as in
`exercise_personas/harness/continuation.py`.
