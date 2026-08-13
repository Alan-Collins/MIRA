# The AI-assisted development exercise

**Audience:** course managers authoring this kind, and anyone maintaining its code paths.
Part of the [per-kind series](README.md); it covers what the exercise is for, how the
session works, and exactly what the summarizer pipeline takes out of it.

---

## 1. What it is

The student is given a written brief for a small command-line tool. They instruct an AI
persona to build it. **The persona is never shown the brief**, and **the student is never
shown the code.** The student's job is to establish whether the tool they now have actually
does what the brief said — by running it.

Every other coding kind in MIRA has the student writing a solution. This one inverts that:
the student holds the specification and writes no solution at all. What they write is the
*probe script* — bash they compose to find out how a program they cannot read behaves.

The asymmetry is enforced, not merely conventional. The tool is compiled to bytecode inside
the sandbox and its `.py` deleted, so it is invokable but unreadable, and a traceback prints
a file and line with no source text. Two channels every other coding view uses are switched
off: the `[CODE CHANGE]` rider that would ride the student's editor contents along with each
chat turn, and the `[TERMINAL OUTPUT]` prefix. Both are stripped server-side as well as
client-side, so a stale or hand-rolled client cannot reopen them. Everything the persona
learns, the student typed on purpose.

Know the boundary: a `.pyc` keeps string literals and identifier names verbatim, so
**bytecode conceals logic, not vocabulary**. Decision points must turn on behaviour, never
on which message the tool prints.

## 2. What it is for

The pedagogical target is not the tool. It is the loop the student has to run to find out
about it:

> form a hypothesis about how the code behaves → design an experiment that would
> discriminate between that hypothesis and its rivals → express the experiment as code →
> run it → refine the hypothesis.

That third step is the one an intro course cares about most. The student begins with a
*concept* — "maybe it treats a blank line as a sequence" — and has to convert it into
working bash: create a file with a blank line in it, run the tool against it, read what
comes back. Creating and examining files, constructing arguments, redirecting output,
comparing two runs that differ in one controlled way. The concept-to-code conversion is
the assessed skill, and the black box is what forces it — a student who could read the
source would never need to write the experiment.

This is also why the kind can sit outside a course's objective structure entirely.
Verifying a tool you cannot read is week-one bash whatever the exercise is nominally about.

### What the decision points are really doing

A manager authors **decision points**: places the brief deliberately leaves open. The
persona is told to resolve anything unsaid in the cheapest way the student's words permit,
so each open point becomes, in effect, a planted bug.

Their purpose is not to be found for their own sake. They exist to **give the student
something to build hypotheses around** — a supply of plausible, concept-bearing candidate
behaviours to design experiments against. Choose them so that discovering one requires
reasoning about a concept the course teaches, not about this tool's trivia.

### Fit with learning objectives

`writes / implements` — yes, **for the probe script only**, and specifically for bash/CLI
criteria. Never target "implements a recursive function" here; the student never writes the
solution. `interprets` and `identifies / locates` are strong (black-box output; locating a
fault by input class rather than by line). `states / defines` is elicited by the instruction
turn itself — specifying a tool precisely *is* a definition. `debugs / corrects` caps at
`partial`: the student diagnoses and directs but never edits source.

A criterion is only genuinely exercised if the **decision points sit on its concept**,
exactly as a broken-code exercise's planted bug must sit on the concept it covers.

## 3. How a session runs

| Piece | Who authors it | Who sees it |
|---|---|---|
| Brief / exercise description | manager | student only |
| Invocation contract | manager | student **and** persona |
| Decision points | manager | persona only |
| Hidden checks | manager | neither |
| Sandbox files | manager | student (Files panel) |
| The tool's source | persona | nobody |
| Probe script | student | student only |

The persona's system prompt is exactly three things: the invocation contract, the open
decision points, and the manager's behavioural instructions. There is no
`{exercise_description}` placeholder in the template, so a careless render kwarg cannot
reintroduce the spec. The persona is given no tools either — a `run_hidden_tests` equivalent
would let it discover the specification it is deliberately denied.

**Probing** — writing a script and pressing Run — is unlimited and free. Every run is a
throwaway container seeded from the same manager-authored sandbox files plus the installed
tool, so the probe script is the entire experiment: anything the student wants to exist,
that script must create, in that run.

**Submitting for checking** runs the manager's hidden checks and is budgeted (0 =
unlimited). The student is told only how many passed, never which failed, unless they spend
a reveal. That asymmetry is the point: the budget exists so the checks cannot replace the
student's own testing.

## 4. What the summarizer extracts

Sessions are summarised through the same pipeline as every other kind
(`ChatService.maybe_run_pipeline` → `Summarizer.run_pipeline`), with a warm-up floor of one
user turn — chat volume is the wrong measure here, since the evidence is in the probes.

### The probe record

Every Run writes a row to **`probe_runs`**: sequence number, script, args, exit code,
stdout, stderr. This is the primary evidence and it is what the extractor is told to score
`writes / implements` against.

`NULL` script or output means *byte-identical to the previous run*, never *empty*. Because
each run starts from an identical sandbox, an adjacent identical script is a true duplicate
and costs almost nothing to store. But a re-run whose **output** changed still stores that
output — it is the only trace a student's nondeterminism finding would ever leave.

Probe runs are deliberately **not** transcript messages. `hidden` on a message means "not
shown to the student"; it does not keep a row out of the model's context. A probe stored as
a message would therefore feed the student's experiments straight back to the persona,
which is the specification leak the whole kind is built to prevent.

### What else goes into the extraction context

- **The transcript**, with the persona's `code` field stripped. Persona turns are stored as
  raw JSON (the model must see its own reply verbatim), so the tool's source used to reach
  the extractor as a side effect. It is never USER evidence and the student never saw it.
- **The invocation contract** — the standard a probe's well-formedness is judged against.
  "Passed `--count` where the contract says `-c`" is a bash observation, and an unmakeable
  one without it.
- **The decision points**, so a probe can be mapped to the concept it circles.
- **The persona's `decision_log`** — which cheap resolution it actually chose, and which
  points the student's instructions pinned down. A runtime fact the point text cannot carry.
- The exercise description, manager prompt, objectives and criteria, as for any kind.

Hidden check *labels and code* stay out. Completion is already deterministic, and a check
is a yes/no, not reasoning.

### How the extractor is told to read it

The `kind_ai_assisted_dev` section of `extract_learning_evidence.md` carries the reading
instructions. In summary: score `writes / implements` against the probe scripts and nothing
else; judge whether each experiment isolates what it claims to test and follows from the
previous result; read the *sequence* as refinement rather than scoring runs individually;
treat chat and probes as one story, since a hypothesis is usually stated in chat and tested
in the next probe; and treat a tool behaving wrongly as a PERSONA_ERROR by design —
evidence about the student's *specification*, never a USER error of implementation.

One distinction worth repeating to anyone reading extracted evidence: "I thought it counted
blank lines" is a fact about this tool and is not a misconception. "I thought `wc -l` counts
characters" is.

### Completion

Deterministic, and separate from mastery. The exercise is complete when some submission
passed **every** check, read from the `[CHECKS p/t]` transcript breadcrumb the live session
writes. The student is never told which checks failed, so a narrative verdict would have
nothing honest to anchor to; the LLM's `exercise_outcome` is overridden by this.

For the same reason, this kind opts out of the criterion-linked completion rule other kinds
use — that would swap a fact (every check passed) for a judgement drawn from a transcript
that deliberately withholds the failures.

An exercise targeting **no** objectives still records its completion, as a single
objective-less `completion_signal` event with status `not_observed`. Without it, the
exercise card would read "none" forever however many checks had passed.

## 5. Authoring checklist

1. Write the brief for the student, and the **invocation contract** for both sides. Keep the
   contract exact — it is the only shared vocabulary.
2. Choose **decision points** that sit on concepts your criteria name, and that turn on
   *behaviour* rather than on printed text.
3. Write **hidden checks** that verify the brief, and set a submission budget that makes
   probing cheaper than guessing.
4. Attach the sandbox files the student will need; remember they cannot add files except
   through their own probe script.
5. Target bash/CLI `writes` criteria, not solution-writing ones.
