# The pair-coding exercise

**Audience:** course managers authoring this kind, and anyone maintaining its code paths.
Part of the [per-kind series](README.md); it covers what the exercise is for, how the
session works, and exactly what the summarizer pipeline takes out of it.

---

## 1. What it is

A student and an AI partner build one small program together, in the two-role convention pair
programming actually uses. **Mode** decides who holds the keyboard:

- **Driver** — the student writes the code. The AI guides in text only and is forbidden from
  producing code in any form: not a fenced block, not inline, not "just this one line". It
  describes changes in words ("add a colon to the end of the `def` line", "the loop needs to
  stop one earlier"). The editor is theirs; Run is theirs.
- **Navigator** — the AI writes the code and the student directs it in plain English. The
  editor is read-only for the student, who steers entirely through chat.

**Focus** (`low` / `medium` / `high`) is a second dial, and it is an attribute of the *AI's*
role, never the student's. In driver mode it sets how much the partner intervenes: `low` gives
concrete line-level nudges and points out bugs immediately, `high` acts as a reviewer and
sounding board that waits for a mistake or a question. In navigator mode it sets how competent
the partner is: at `low` it does not know how to do the task, makes recognisable mistakes, and
depends on the student for everything; at `high` it knows the answer and merely defers.

That asymmetry is the single most important thing to understand about authoring this kind, and
§2 explains why it inverts.

## 2. What it is for

Writing code is the obvious half. The half this exercise exists for is **communicating about
code precisely enough that another party can act on it** — the skill that is hard to practise
alone, because a solo programmer never has to externalise a plan.

Both modes attack that, from opposite sides:

- Driver makes the student *author* the artifact while defending its design out loud to a
  partner who asks why.
- Navigator makes the student *specify* the artifact with nothing but English. They cannot
  reach past a vague instruction and type the thing they meant; the code that appears is the
  code their words produced.

Navigator therefore has two good uses: an early-course on-ramp for students not yet fluent
enough to type code, and a design-articulation exercise for students who are. Both benefit
from the partner being *worse*, not better — which is why the focus dial inverts.

### Why focus inverts between the modes

Focus governs how much of the thinking the AI does. In driver mode, the student is producing
the demonstration, so a high-focus partner that withholds help maximises how much of it is
theirs; a low-focus partner hands over reasoning the student then echoes, and echo caps at
`partial`.

In navigator mode the AI is producing the artifact, so the relationship reverses: a low-focus
partner that is deliberately incompetent forces the student to supply every decision, which is
the whole signal; a high-focus partner writes clean idiomatic code from a one-line hint and
lets the student coast. **For a navigator exercise, reach for `low` (or `medium`).**

### Fit with learning objectives

Driver is the home of `writes / implements`, and the natural place for `debugs / corrects`.
With instructions that demand a spoken prediction before each run it can also elicit
`predicts / traces` — but the ordering is only as reliable as the persona and the student's
discipline, so [predict & run](predict-and-run.md) is the better instrument when the criterion
is the point.

Navigator **cannot** produce `writes / implements` evidence. `course/verb_kind_fit.py` treats
navigator + `writes_implements` as a `blocking` `navigator_writes` issue: the mentor's
`create_exercise` refuses it and the manager form warns. The student authors no code, so the
criterion caps at *partial* forever. What navigator does elicit is what the student
*articulates* against a live artifact: `distinguishes / chooses`, `explains / justifies`,
`states / defines`.

`interprets` and `identifies / locates` are reachable in both modes but incidental — nothing
in the shape of the exercise forces them.

## 3. How a session runs

| Piece | Who authors it | Who sees it |
|---|---|---|
| Exercise description | manager | student **and** persona |
| Starter code | manager | both |
| Manager instructions | manager | persona only |
| Sandbox file listing | derived at authoring time | both (student via the Files panel) |
| Hidden tests | manager | persona only (full source), never the student |
| The solution | student (driver) / persona (navigator) | both |

### What the partner can see, and when

The partner sees code **only when a message is sent**. Pressing Run does not tell it anything —
the run is for the student. When the student sends a chat turn, the client rides their editor
contents along as a `[CODE CHANGE]` message and any pending run output as a
`[TERMINAL OUTPUT]` block. The server parses the `[CODE CHANGE]` payload, saves it as the
current code snapshot (so `run_hidden_tests` tests what the student is actually editing) and
does **not** re-run it.

That snapshot-on-send is also what the code history arrows step through: code is versioned per
message, by whoever is coding.

Both personas are told to say what they are about to do in one short sentence before calling a
tool — the student sees it immediately, while the tool runs, and it is the only thing
explaining why the session paused. Every content rule applies to that sentence too.

### The navigator's reveal problem

The navigator's `response_message` and `code` render to the student **simultaneously**. A
question and the code answering it, sent in one reply, arrive together — so "what do you think
this will print?" alongside the printing code is not a prediction, it is a quiz with the answer
attached.

The prompt solves this with a two-turn protocol: put the question in `response_message`, set
`code` to language `none`, and stash the intended code in the private `planned_code` field.
Next turn, once the student has answered, move it into `code`. A separate `scratchpad` field
holds strategy rather than withheld code — a flaw deliberately left in place as a teaching
moment, or where the persona is in a multi-step plan. Neither field is ever shown to the
student; both are replayed back into the persona's own earlier messages.

Navigator also follows a strict incremental protocol: greet, restate the task, ask what the
first step should be, then implement **only** the step directed, ask one teaching question
about what was just written, and stop. Never move on without direction.

### Hidden tests

When the exercise carries `hidden_tests`, the persona's system prompt includes their **full
source** in a `<hidden_tests>` block, and it is offered the private `run_hidden_tests` tool
(`orchestration/tools/pair.py`, gated on the exercise having tests *and* evidence persistence
being wired). The source is the map — what each case checks, including the setup behind each
assertion — and a tool result is the "you are here".

The persona must never show, quote or paraphrase the test code, raw output, or exact
assertions. A failure gets translated into ordinary tutoring guidance about the *behaviour*
that is wrong, never the test that caught it.

**Do not add hidden tests to a navigator exercise.** The AI wrote the code, so the tests grade
the AI's work, and passing them says nothing about the student.

## 4. What the summarizer extracts

Standard pipeline, **warm-up floor of one human turn** — with one bypass: if the hidden tests
have passed, the pipeline runs regardless of turn count. A student who solved the task without
saying anything has produced completion-grade evidence, and dropping it because the conversation
was short would lose exactly the strongest sessions.

The extractor's framing for this kind is short and blunt: the human and the persona are pair
coding; the human's errors are USER_ERRORs, and mistakes the persona introduced deliberately
(the low-focus navigator's stock in trade) are PERSONA_ERRORs.

Everything else follows the general rules, and two of them bite hard here:

- **Code the student pasted or trivially edited from the persona is not their `writes`
  evidence.** This is the driver-mode failure to design against — an over-helpful partner that
  narrates the fix produces a session full of correct code that credits nobody.
- A hint that merely names a direction or a tool does **not** cap credit. If the persona says
  "what could you use to see what's in that directory?" and the student composes the command
  themselves, that is the student's demonstration. What caps credit is the persona supplying
  the demonstration itself.

### Completion

`Summarizer._normalize_exercise_outcome_by_kind` anchors completion to the hidden tests: for a
`pair_coding` exercise **with** hidden tests, a `completed` verdict requires the latest hidden
test run to have passed. A failing or absent run rewrites the LLM's verdict down to
`in_progress`, with the rationale saying so.

An exercise **without** hidden tests keeps the extractor's narrative verdict, and
`_has_kind_completion_definition` reports no deterministic definition for it — its card shows
an assessed dot only via the targeted-criteria fallback.

Ticking completion criteria overrides both: completion then means every ticked criterion
reached at least `partial` in the latest attempt. That is the structural fix for the
tests-pass trap, and in navigator mode it is the *only* honest option.

## 5. Authoring checklist

1. Pick the **mode from the verb**. A `writes` criterion means driver; the tooling blocks it in
   navigator, and rightly.
2. Pick the **focus from the mode**: high for driver when you want independent demonstration,
   low for navigator when you want the student to supply the thinking.
3. State the goal in the description, and **not the approach**. Give a small skeleton, not a
   working program.
4. Put the evidence beat in the manager instructions — have the partner *elicit* predictions
   and justifications rather than hand them over. For a `predicts` criterion, require the
   prediction to be spoken in chat *before* the run; a comment above a line is not "before".
5. **Hidden tests: driver only**, and they must exercise the student's own code with correct
   expected values. Prefer a function-based program so tests can call it with several inputs.
6. Wire completion to the criteria that define "done", not to the tests passing — and in
   navigator mode, always.
