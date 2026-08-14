# Session kinds

**Audience:** course managers, and anyone maintaining these code paths.

One document per kind of session a student can be in. Each answers the same three questions —
what it is, what it exists for, and how it actually works end to end, including exactly what
the summarizer pipeline takes out of it.

These are design documents, not how-to guides. For the practical authoring workflow see
[authoring-exercises.md](../authoring/authoring-exercises.md); for the criteria everything here is scored
against, [authoring-learning-objectives.md](../authoring/authoring-learning-objectives.md).

## The exercise kinds

| Doc | The student… | Strongest verbs |
|---|---|---|
| [TA office hours](ta-office-hours.md) | teaches a confused AI student | `states`, `explains`, `distinguishes` |
| [Pair coding](pair-coding.md) | writes code with an AI partner (driver), or directs one (navigator) | `writes` (driver), `explains` / `distinguishes` (navigator) |
| [Broken code](broken-code.md) | diagnoses one planted bug in writing, then fixes it | `debugs`, plus `identifies`, `predicts`, `explains` |
| [Predict & run](predict-and-run.md) | commits a written prediction of a snippet's output, then runs it | `predicts` (purpose-built) |
| [AI-assisted development](ai-assisted-development.md) | specifies a CLI tool, then probes the black box they get back | `writes` (the probe script), `states`, `interprets` |

## The other session kinds

| Doc | What it is |
|---|---|
| [Mentor chat](mentor-chat.md) | The standalone advisor: full learning history, course lookup, creates exercises |
| [Mentor popup](mentor-popup.md) | "Ask Mentor" inside an exercise: scoped, brief, and always recorded as assisted |
| [Test-out](test-out.md) | A strict, flat assessment that can exempt a student from an objective |

## Shared machinery worth knowing once

Several rules cut across every document here, and it is easier to learn them once than five
times.

**Completion is not mastery.** They are separate axes and are computed separately. A student can
finish an exercise while still showing a gap, or demonstrate mastery in a session they left
unfinished. Exercise cards show both rather than picking a winner.

**Completion precedence** (`exercise/state_aggregation.py::completion_summary`, mirroring the
summarizer's normalizer order):

1. **Ticked completion criteria**, when the exercise has them — complete once every ticked
   criterion reaches at least `partial` in the latest attempt. AI-assisted development is exempt:
   its hidden checks *are* its definition, and a tick would replace them rather than add to them.
2. **The TA topic roll-up**, for office hours — the only kind whose completion spans several
   sessions, because its sessions are per topic.
3. **The per-kind deterministic signal**: hidden tests passing (pair coding, broken code), every
   snippet predicted and run (predict & run), a submission passing every check (AI-assisted
   development).
4. **The targeted-criteria roll-up**, as a fallback so an exercise that configures none of the
   above still reports something.
5. Otherwise `not_applicable` — an absent signal, never "unmet".

**The warm-up floor** decides whether a session is summarized at all: **one genuine human turn,
for every kind.** A hidden system-written row — the auto-greeting seed the persona is answering,
the `[SHARED EXERCISE]` marker, the `[CHECKS p/t]` breadcrumb — is not a human turn and does not
clear it, so a session the student never spoke in is never summarized.

The floor used to vary by kind (3 for TA office hours, 2 for pair coding, test-out and the
standalone mentor), on the assumption that open-ended dialogue spends its opening exchanges on
preamble carrying nothing scorable. User testing showed students jump straight into informative
messages, so the higher floors were discarding real sessions rather than filtering noise.

Pair coding additionally bypasses the floor when the hidden tests have passed — a verifiably
complete task is worth keeping even from a session with no human turn at all.

Standalone mentor chats are additionally gated on the mentor having flagged a learning signal;
test runs and manager-owned sessions never write student evidence at all.

**The verb sets the evidence bar**, not the exercise kind. `prompts/shared/verb_evidence_standards.md`
is the single source of truth, injected into every prompt that needs it. `prompts/shared/exercise_kind_evidence.md`
carries the verb × kind fit table, and `course/verb_kind_fit.py` is the deterministic subset of
those rules that blocks or warns at authoring time.
