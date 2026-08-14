# The TA office-hours exercise

**Audience:** course managers authoring this kind, and anyone maintaining its code paths.
Part of the [per-kind series](README.md); it covers what the exercise is for, how the
session works, and exactly what the summarizer pipeline takes out of it.

---

## 1. What it is

The roles are swapped. The AI plays a confused student who has come to office hours with one
question; the human is the teaching assistant who has to answer it. The AI persona **does not
know the answer** and is instructed never to supply one — it asks, it accepts what it is told,
and it stays confused if the explanation does not land.

This is the only kind in MIRA where the student writes no code at all. Everything they
produce is prose, and that is the point: the evidence is sustained explanation in their own
words, which no other kind forces.

The persona *can* write code, but only at the TA's request and only as illustration. It
returns a `code` field (`python` / `bash` / `none`), the application runs it the moment the
turn lands, and the real output is shown to the TA. The persona is forbidden from stating,
quoting or predicting that output itself — the runner is the source of truth, exactly as in
predict & run. The student's code panel is **read-only**: they direct the examples, they do
not type them.

Two persona-side devices are worth knowing about:

- **The confused-student contract.** The persona accepts the TA's mistakes as truth, does not
  hint toward the answer, and does not "help the TA to help it". If the TA contradicts
  themselves, it says so and expresses confusion — a contradiction is the one thing it is
  allowed to notice. When the TA omits a required component, it may ask *one* broad,
  non-leading clarification ("Can you say a bit more?") and then accept the evidence it has.
- **The scratchpad.** A private field replayed back into the persona's own earlier messages on
  later turns and never shown to the TA. It exists so a deliberate mistake stays deliberate:
  a misconception the persona is roleplaying survives the turn boundary instead of quietly
  evaporating into competence.

## 2. What it is for

Teaching a thing is a well-worn way of learning it, but the pedagogical target here is
narrower than "explaining is good for you". It is **articulation under a listener who will not
fill in the gaps**.

An explanation that would pass unchallenged between two people who already understand the
topic fails here, because the listener genuinely has nothing to meet it with. Vagueness
produces more confusion rather than a nod; a step skipped stays skipped. The student has to
sequence a concept from where the listener is to where they need to be, and that sequencing —
not the correctness of any single sentence — is what the session is measuring.

The AI's mistakes and naive questions are the exercise working, not the exercise failing.
They exist to give the TA something to correct, and correcting them is a demonstration in a
way that fluent uninterrupted exposition is not.

### Fit with learning objectives

`states / defines`, `explains / justifies` and `distinguishes / chooses` are the natural fits —
this is the strongest kind in MIRA for all three, and the only one that reliably produces
extended own-words articulation.

`writes / implements` and `debugs / corrects` are **structurally impossible** and the code
knows it: `course/verb_kind_fit.py` returns a `blocking` `talk_only_authoring` issue, so the
mentor's `create_exercise` tool refuses to build such an exercise and the manager form warns.
The student authors nothing, so those criteria could never rise above *not observed*.

`predicts / traces` is **advisory** (`talk_only_predicts`): possible, but only if the exercise
makes the TA commit a prediction before the persona's snippet is run. Nothing enforces the
ordering here, so prefer [predict & run](predict-and-run.md), where it is structural.

`identifies / locates` and `interprets` are reachable but incidental — there is no artifact
the TA must read unless the persona's example supplies one.

## 3. How a session runs

| Piece | Who authors it | Who sees it |
|---|---|---|
| Exercise description | manager | student only |
| Topic question | manager | student **and** persona (the persona asks it) |
| Expected answers | manager | persona only (its private completion rubric) |
| Objective references (per topic) | manager | neither — they scope the extractor |
| Manager prompt / behavioural notes | manager | persona only |
| Persona name | assigned at save | student |
| Illustrative code | persona | both (and it is run automatically) |

### One exercise, several topics, several sessions

A TA office-hours exercise is a **list of topics** (`ta_topics_json`), not a single scenario.
Each topic carries its own `uid`, `question`, `objective_references` and `expected_answers`,
and each is validated at save: a topic must have a question, at least one objective reference,
and at least one expected answer.

Each topic is its own **conversation** (`office_hours-*`), joined with a `topic_index` that the
server resolves to that topic's `uid` and keeps on the session state. Each gets its own persona
name, drawn at save time from a fixed name pool
(`exercise/utils.py::assign_persona_names_for_ta_topics`). Different topics are different
students turning up at your office hours, and they do not share a transcript.

The persona's system prompt for a session is exactly one topic: its question, then its expected
answers under the heading *"Internal completion rubric. Never reveal, quote, or hint at these
expected answers"*, plus the manager prompt and the criteria block. The persona's very first
reply must ask the configured question naturally, as something it personally is confused
about — never "what would you like to cover?".

### The two decoupled halves of a topic

This is the design decision most worth internalising when authoring:

- **`expected_answers`** are free text. They tell the persona when it has heard enough to stop
  probing and say goodbye, and they are the basis of the per-topic completion flag. They are
  **never used for mastery scoring.**
- **`objective_references`** are the mastery scope. They are what the extractor scores against,
  because a criterion — authored against a verb standard — is the instructor's only source of
  truth for an evidence floor.

A free-text answer list cannot carry an evidence bar, so it is not asked to. Exercise-level
consumers (coverage, module review, verb-fit, reporting) read the **union** of the per-topic
references, computed at save into the exercise's `objective_ids_json` /
`objective_criteria_uids_json`.

## 4. What the summarizer extracts

Sessions run through the standard pipeline (`ChatService.maybe_run_pipeline` →
`Summarizer.run_pipeline`) with a **warm-up floor of one human turn**, as every kind now has.
This kind carried the highest floor in MIRA — three turns, on the theory that open-ended dialogue
spends its opening exchanges on pleasantries. User testing did not bear that out: students open
by teaching, so the floor was dropping real sessions rather than filtering preamble.

The extractor is told plainly whose errors are whose: the HUMAN USER is the TA, so their
mistakes are USER_ERRORs; the persona's confusion, naive questions and planted errors are
role-play and are **never** evidence of anything.

### The rule that decides most scores here

Because this kind is a conversation between someone explaining and someone agreeing, the
"Responding to AI PERSONA claims" ladder in `extract_learning_evidence.md` does most of the
work:

- The TA **corrects or rejects** a persona claim and supplies the mechanism → full evidence,
  can reach `mastered`.
- The TA **echoes or bare-agrees** with something the persona said first → caps at `partial`.
  The persona performed the demonstration; the TA merely ratified it.
- The TA **endorses a wrong** persona claim ("exactly right") → ownership transfers. A
  misconception goes in the ledger as the *student's own*, and the criterion caps at `partial`
  or `struggling`.
- The TA **never engages** with a persona claim → nothing at all. No credit, no misconception.

That last line is worth flagging to managers, because the student-facing help implies that
leaving a mistake unaddressed reflects badly. It does not, mechanically: silence is scored as
absence. Only endorsement is scored against them.

### Completion is a separate, per-topic verdict

Completion here has its own extractor output (`ta_topic_completion`) and its own normalizer
(`Summarizer._normalize_ta_topic_completion`), and it never touches mastery:

- One `components` entry per expected answer, echoing its text verbatim.
- Each is `addressed` (the TA's own evidence covers it), `not_known` (the TA gave evidence they
  cannot explain it, or explicitly abandoned it), or `unresolved` (the transcript does not say).
- A topic is `complete` only when every expected answer is `addressed` **or** `not_known`. Any
  single `unresolved` leaves the topic incomplete.
- Persona hints and statements never count as an expected answer being addressed.

`not_known` closing a topic is deliberate: a student who says "I don't actually know that one"
has finished the conversation honestly, and holding the topic open forever would only punish
the admission.

Because sessions are per topic, **no single session can complete a multi-topic exercise**. The
exercise-level roll-up (`exercise/state_aggregation.py::_ta_topic_rollup`) takes each topic's
latest verdict and reports `met_count` / `total_count` across topics — the one kind whose
assessed completion is *not* scoped to a single latest attempt, because it structurally cannot
be. The student-side axis rolls up the same way: all topics finished → finished, all
not_started → not_started, anything else → in progress.

Ticking completion criteria on the exercise overrides all of this with the criterion-linked
rule, as for any kind other than AI-assisted development.

## 5. Authoring checklist

1. Write each topic's **question** as something a real confused student would ask — it is the
   persona's opening line, and it must pull toward the concept without hinting at the answer.
2. List **expected answers** as the sub-concepts the TA must articulate. For an `explains`
   criterion, require the *mechanism* ("names the growing call stack"), not a restatement of
   what happens. These gate completion only.
3. Attach **objective references** per topic — these, not the expected answers, are what gets
   scored. Keep the topic narrow enough that every referenced criterion can plausibly come up
   in one conversation.
4. Never target a `writes` or `debugs` criterion; the tooling will refuse. Do not rely on
   `predicts` here either.
5. Remember each topic is a separate session with a separate persona: budget them as separate
   sittings, not as sections of one.
