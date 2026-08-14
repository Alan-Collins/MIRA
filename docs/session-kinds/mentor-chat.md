# The standalone mentor chat

**Audience:** course managers, and anyone maintaining its code paths. Part of the
[per-kind series](README.md). This is not an exercise kind, so it does not follow the
per-kind template: there is nothing to author, no completion to define, and the interesting
design questions are about memory, tools, and what a teaching conversation is allowed to
record.

Its in-exercise sibling is documented separately in [mentor-popup.md](mentor-popup.md).

---

## 1. What it is

A one-on-one chat with an AI academic advisor, opened from the home screen and living at
`mentor-standalone-*` conversation ids. Students may keep several, titled and listed like any
other conversation, and return to them.

It is the only surface in MIRA that can see a student's whole record — every objective's state
and trend, the evidence behind it, their past sessions and the code they wrote in them — and
the only one that can act on it, up to and including building them a new exercise mid-sentence.

Everything else in MIRA is a task with a shape. This is the part with no shape, which is what
makes its design mostly a series of restraints.

## 2. What it is for

Three jobs that no exercise can do, because each of them requires looking *across* exercises:

- **Orientation.** "Where are my biggest gaps?" — a question answerable only from the profile.
- **Concept teaching on demand.** The one place a student can simply ask, and be taught,
  without a scenario wrapped around it.
- **Prescription.** Deciding what to practise next, and creating the practice when nothing
  suitable exists.

There is a fourth that is easy to miss: it is the **release valve** for every other kind. The
office-hours persona will not explain, the prediction coach will not confirm, the debugging
coach will not locate the bug. Those refusals are load-bearing, and they are only tolerable
because a student who is genuinely stuck has somewhere to go that will answer.

## 3. What the mentor knows

Four pieces of context, assembled per turn:

- **A personality.** One of four selectable voices, loaded from `prompts/mentor/personalities/`
  — `warm` (Dr. Avery), `formal` (Professor Whitfield), `socratic` (Dr. Mercer), `mentor`
  (Dr. Solis). Resolved per user, falling back to a deployment-wide default. On top of any
  voice, the prompt requires professional academic language and forbids matching a student's
  coarse register.
- **The student's name**, when known.
- **The sandbox environment block** — which runner images are ready, so an exercise it creates
  can name an environment that exists.
- **The current learning brief** — a short, regularly-updated summary of state and trend on
  each tracked objective, delivered inside a `<session_context>` block on the latest user
  message.

The instruction about that last one is the one worth quoting: treat it as **your own memory of
your shared history with them, not as a briefing document about a stranger**, and never refer
to "the learning brief" or "the learning profile" by name. A mentor that says "your profile
indicates a gap in loop bounds" is reading a file at someone. A mentor that says "loops keep
tripping you up" is remembering. The information is identical; only one of them is a mentor.

For the same reason the `<session_context>` block is never quoted back or attributed to the
student — the system wrote it, not them.

### Criteria that need an unassisted demonstration

When the brief marks a criterion **"needs an unassisted demonstration"** (`pending_unassisted`
in `get_objectives_overview`), the student reached it only with a mentor's help and it is being
held at *partial* until they show it solo. The prompt treats this as an opening rather than a
footnote: offer them the unassisted rep — a targeted exercise, or a quick test-out — to lock it
in. §6 explains where that cap comes from.

## 4. What the mentor can do

Roughly twenty tools, in five groups.

**Learning history** — `get_student_learning_brief`, `get_objective_history`,
`get_recent_learning_evidence`, `get_objectives_overview`.

**Course content** — `get_current_course_context`, `get_objective_summary`,
`get_objective_material`, `get_objective_excerpt`, `get_material_section`,
`get_assignment_context`.

**Exercises** — `create_exercise`, `get_exercise_authoring_guide`, `list_student_exercises`,
`get_exercise_summary`, `get_exercise_code`, `get_exercise_session_detail`.

**Past sessions** — `list_mentor_sessions`, `get_session_summary`, `get_session_transcript`,
`list_exercise_sessions`. These return only the requesting student's own sessions; an id that is
not theirs comes back as not found, and the mentor relays that plainly rather than guessing at
the contents.

### Debriefing an exercise: two halves

A session summary says what the student **demonstrated**. It says nothing about what they were
asked to do or what they were looking at — so a mentor working from one alone is debriefing a
bug it cannot see, predictions about snippets absent from the transcript, or probe runs that were
never transcript messages at all.

`get_exercise_session_detail(exercise_id, conv_id?)` is the other half, assembled from the same
artifacts the summarizer's extraction context draws on: the task, the kind's own materials (the
buggy program **and its answer key**, the ordered snippets, the topic and its expected answers,
the invocation contract with the decision points and the reading the tool actually took), the
student's code, their probe runs, the hidden-test or `[CHECKS p/t]` verdict, and whether a
broken-code editor was ever unlocked. Each kind's payload is prefixed with a short
*how this exercise works* brief (`prompts/mentor/debrief_briefs/`) explaining the roles and what
the transcript's markers mean.

Most of that was withheld from the student **during** the exercise. That concealment protects
roleplay fidelity while they work; it is not a secret, nothing in MIRA is graded, and working
through the real answer afterwards is a legitimate way to finish learning it. Two things stay out
on **cost**, not secrecy: the `ai_assisted_dev` tool source (the largest block in any transcript)
and hidden-test source (bulky; the verdict is the part that matters).

The brief rides on the tool result rather than living in the system prompt because shares queue,
so one conversation can debrief exercises of several kinds, while the opening section is chosen
once from a session-stable signal.

`list_exercise_sessions` exists because a `conv_id` was otherwise unreachable: the share marker
carries one only when the client had it in local storage, a repeated exercise has one session per
attempt, and a TA exercise one per topic.

**Housekeeping** — `set_student_name`, and `flag_learning_signal` (§6).

### The retrieval policy is a restraint, not a capability

The prompt's default is emphatically **the model's own knowledge**. Course-material lookup
exists to learn *what this instructor taught*, not to re-derive things the model already knows,
and pulling material it does not need costs tokens and slows the student down.

Retrieval is warranted when **course-specificity is load-bearing**: the student points at a
course artifact, the answer must match the instructor's definitions or notation, assignment
timing or policy is in play, or practice is being recommended. Not when the student merely
frames a general question as "from class". If the instructor's framing diverges from the
general consensus, surfacing that — and suggesting the student take it up with their
instructor — is treated as a feature.

Once warranted, retrieval drills in stepwise (overview → objective summary → pointers →
excerpts → raw section) and stops as soon as it has enough. Course-run slugs come from the
`<course_context>` block; the mentor never asks the student for one and never invents one.

### Creating exercises

The mentor can create **three** kinds: `ta_office_hours`, `pair_coding`, and `broken_code`.
Predict & run and AI-assisted development are manager-authored only — both need authored
artifacts (an ordered snippet list, an invocation contract with decision points and checks)
that do not survive being improvised mid-conversation.

Before calling `create_exercise` it must call `get_exercise_authoring_guide`, which holds the
field-by-field rules and is deliberately kept out of always-on context to save tokens. Verb/kind
fit is validated at creation (`course/verb_kind_fit.py`), so the mentor cannot create a
navigator exercise targeting a `writes` criterion, or an office-hours exercise targeting
`writes` or `debugs`.

The high-value variant is **inject-a-bug**: pull the student's own code from an earlier session
with `get_exercise_code`, plant one bug in it, and build a broken-code exercise around it.

The priority order is stated as policy: active gaps (`misconception` / `struggling`, then
`partial`) before untouched objectives; an existing manager-made exercise before authoring a
duplicate; `create_exercise` reserved for a clear gap nothing covers.

When it refers to exercises, the rule splits: one it just created is pasted as the clickable
launch link the tool returns (`[Exercise title](#/exercise/123)`); an existing one is named,
never given as a numeric id, with the home-screen section to find it in.

### Assignments

When `<session_context>` carries an `<active_assignment>` block, the mentor is in office-hours
mode for that work, under a guardrail that always applies: **never produce a runnable solution
for an assignment before its due date.** Before relying on any timing or policy detail it calls
`get_assignment_context`, which returns the exact pre-/post-due policy and any instructor
addendum.

## 5. How a conversation starts

The mentor takes the first turn, and the prompt has three mutually exclusive opening sections
selected by the situation:

- **First meeting** — introduce itself briefly, say in a sentence what it can help with, ask
  how they would like to be addressed if the name is not known, end on an open question. No
  menu of features.
- **Returning** — pick back up as a familiar mentor, drawing on what it knows of their recent
  trajectory without narrating a status report.
- **Shared exercises** — the conversation was opened from an exercise the student sent over via
  the exercise menu, and the history begins with hidden `[SHARED EXERCISE]` markers. The mentor
  grounds itself **before** saying anything, down a three-step ladder —
  `get_exercise_session_detail` (what the exercise was and what they did),
  `get_exercise_summary` (what they demonstrated), `get_session_transcript` (their exact words)
  — then acknowledges the specific exercise and, when the marker carries a `Topic:` line,
  proposes that flagged area as the starting point.

Shares queue up like notifications, so a student can flag several exercises over a week and
work through them in one conversation.

Sharing fires the summarisation pipeline for that session (`share-with-mentor` →
`maybe_run_pipeline`, idempotent under the watermark). Nothing else did: the pipeline runs when a
session ends or when the backstop sweep reaches it, so a student who shared and opened the review
immediately could meet a mentor with no summary at all. When one still is not ready, the review
queue says so on the row and the mentor works from the detail and the transcript rather than
telling the student it has no record.

## 6. What gets recorded, and what does not

**By default, standalone mentor conversations are not summarized at all.** Most are logistics,
orientation, or exercise planning, and none of that is evidence of what a student understands.

The mentor opts a conversation in by calling **`flag_learning_signal`** once the conversation
becomes a genuine mentor–mentee discussion of course concepts — it explained or probed a
concept, checked understanding, worked through reasoning, or surfaced and corrected a
misconception. It passes the objective slugs discussed so assessment is scoped there; omitting
them assesses against all the student's active objectives. Calling it more than once is
harmless: the flag stays set and slugs accumulate. It is a **silent background action** and is
never mentioned to the student.

Explicitly not flagged: logistics, "what can MIRA do" chats, and conversations whose substance
is *designing or recommending an exercise* — the real practice happens later, inside the
exercise.

The gate is enforced at the single pipeline chokepoint (`ChatService.maybe_run_pipeline`):
an unflagged `mentor_standalone` session is skipped there, which also keeps the backstop sweep
and the manager-analytics branch from running on it. Two other exclusions sit alongside it:
test runs, and any **manager-owned** session — a manager is an instructor, not a tracked
learner, so their practice never writes student evidence.

### Guided evidence, and why it caps

A flagged session runs the standard extractor with its `kind_mentor_standalone` section, which
adds one field and one warning. The warning: the mentor is *actively teaching*, so separating
what the student independently demonstrated from what they were just told is the whole job.
The field:

- **`guided: true`** — the demonstration was scaffolded by the mentor in the same exchange:
  they restated or applied a concept right after it was explained, or only got there with
  prompting.
- **`guided: false`** — they reasoned to it independently.

A `guided` item is tagged `assistance_context: mentor_standalone` on the evidence row, and
`learning/state_service.py` treats that (alongside `mentor_popup`) as **assisted**: it cannot
drive a criterion to `mastered` on its own, and holds it at `partial` with `pending_unassisted`
set until an unassisted mastery event reinforces it. That flag is what the brief surfaces as
"needs an unassisted demonstration", closing the loop back to §3.

Other pipeline specifics for this kind: **warm-up floor of one human turn**; `exercise_outcome`
is meaningless (there is no exercise) and is set to `insufficient_evidence`; and the extractor
is told there are **no PERSONA_ERRORs** in mentor sessions — the mentor is a genuine advisor,
not a persona playing a pedagogical role, so it is not roleplaying mistakes for the student to
catch.

## 7. Boundaries worth remembering

- **Mastery criteria are an internal evaluation lens.** Never quoted verbatim to the student,
  never turned into a checklist to tick through. The mentor teaches in its own voice.
- **Backend-gated tool output is respected.** When a course or assignment tool says content is
  withheld, the mentor does not infer, invent, or reveal it.
- **No refetching within a turn.** The tool-call budget is for breadth, not repetition.
- **It cannot see a session in progress.** A student mid-exercise who wants help there wants
  the [popup mentor](mentor-popup.md); the standalone mentor works from summaries and stored
  code, not a live editor buffer.
