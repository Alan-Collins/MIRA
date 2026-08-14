# The test-out assessment

**Audience:** course managers, and anyone maintaining its code paths. Part of the
[per-kind series](README.md). A test-out is not an exercise kind — there is nothing to author,
and it appears in no exercise list — but it is a distinct session kind with its own persona, its
own extraction pipeline, and the strictest recording rules in MIRA. This document uses its own
shape for that reason.

---

## 1. What it is

A student who believes they already know an objective can open a short assessment from **My
Skills** and try to demonstrate it, skipping the practice. The session runs at `testout-*` with
the target objective recorded on the session row (`sessions.testout_objective_id`), and it is
conducted by an **assessor** — an examiner, not a mentor.

Any objective the student has not already mastered can be tested out of
(`learning/objectives_view.py`: `can_test_out` is true unless the state is `mastered`, and the
student has not opted out). Where the objective's targeting exercises imply a language, the
assessment is coded and defaults to it.

The assessor does not decide the result. It probes, then calls `submit_for_assessment`, which
runs an **independent extraction pipeline** over the transcript and hands back a verdict the
assessor merely relays.

## 2. What it is for

The obvious purpose is exemption: not making a student who already understands recursion sit
three recursion exercises.

The design purpose is narrower and more interesting — it is the one place in MIRA where the
evidence has to be **unassisted by construction rather than by inference**. Everywhere else,
the pipeline works out how much of a demonstration belonged to the student by reading the
persona's contribution around it: did the mentor explain this first, did the pair partner write
the line, did the coach narrow the field. Here that judgement is removed from the problem. The
assessor teaches nothing, confirms nothing, and gives no signal at all, so anything in the
transcript that looks like understanding is the student's.

That is also why it is the natural partner to the assisted-evidence cap. A criterion held at
*partial* with `pending_unassisted` — reached only with a mentor's help — needs exactly one
thing to lock in: a demonstration nobody helped with. Both mentors are instructed to offer a
test-out for precisely that.

### Why the assessor is flat

The persona is required to give **no signal either way**: no "exactly", no "good explanation",
no "not quite", no praise or criticism of how clearly something was put. Two reasons, and both
are structural rather than stylistic:

- **Anything the assessor asserts can be repeated back, and a repetition is not a
  demonstration.** The moment it confirms a claim, every later answer that touches it is
  compromised.
- **A student told mid-assessment that they got something wrong often abandons the session and
  restarts** — which throws away the evidence for every criterion they *had* demonstrated, not
  just the one they missed. Flatness protects the student's own record.

The same reasoning produces the rule against revisiting: when a student says something
incorrect, the assessor notes it, treats that criterion as not demonstrated, and moves on. It
does not argue, correct, or come back to the claim later. Debating a wrong answer teaches the
right one, which is the single thing it must not do — and returning to covered ground
communicates the error as plainly as saying it would, because you only revisit an answer that
was bad. A second attempt is not needed on record: the independent review sees the whole
transcript and scores each criterion on its merits.

Live feedback on what a student says is the mentor's job. The assessor's parting message is
where it becomes appropriate again (§4).

## 3. What actually gets assessed

The rubric is assembled per session by `learning/testout_rubric.py` from what currently
**blocks** the objective's mastery:

- **Unmastered criteria**, in position order. Criteria the student already mastered in earlier
  sessions are deliberately omitted — they are not re-quizzed, and they stay mastered. The
  deterministic objective roll-up still sees their prior events and flips the objective once
  the remaining criteria land.
- **Open misconceptions** linked to that objective, from the belief-gap ledger. An objective
  with every criterion mastered still cannot test out while a linked misconception is open, so
  clearing one here can be what flips it.

Both go into the assessor's prompt as a **private checklist**, never quoted or revealed. It
works through them, asking a follow-up for any criterion not yet demonstrated — a student with
real mastery may simply not have covered every point in their first answer, so a criterion is
only concluded missing after it was asked and could not be demonstrated.

Misconceptions need more care than criteria. The assessor must **never state the misconception
or the correct answer**, and must not say "you used to think X". It asks a neutral, open
question requiring the student to explain or apply that concept in their own words: a correct
answer shows the belief is gone, a wrong one shows it persists.

One degenerate case is handled explicitly. If an objective is not mastered yet exposes no
unmastered criterion and no open misconception, `build_testout_rubric` returns the full
criterion list with `fell_back=True` — the checklist is never empty — and callers raise a
manager concern, because that state is a bug rather than a student situation.

## 4. How a session runs

The assessor opens by describing what will happen: that it is assessing understanding of some
key concepts, that it may ask for written explanations or code, that **code is only sent when
the student sends a message**, and that their responses will go to an independent review at the
end.

It then works the checklist: ask the student to explain the concept in their own words and
apply it, then probe with follow-ups and edge cases. Open questions, not yes/no ones. It keeps
the session focused and reasonably short — every criterion and every listed misconception put
to the student once, and no further. Opening new ground after the checklist is covered is
busywork.

Concluding takes **two messages**, and the student sees them a minute or so apart:

1. **Alongside the tool call**, a short message saying their responses are being submitted for
   independent review and asking them to wait. Grading takes a moment, and this message is all
   they have while it runs — a bare tool call leaves them looking at a silent screen.
2. **After the tool returns**, the official verdict, relayed plainly. On a non-pass, a brief
   note that they can review the gaps with the mentor and try again later.

Once submitted, the transcript has already been graded and nothing said afterwards can change
the result — so the assessor is finally allowed to **name the topics where gaps remained**, and
is told it should. A student who leaves knowing only "you did not pass" has nothing to act on.
It points them at the mentor for those topics rather than teaching the concept itself.

## 5. How it is graded

A separate prompt (`pipeline_workers/extract_testout_evidence.md`) is used instead of the
general extractor, selected on `session_kind == "testout"`, and it applies a deliberately
strict bar:

- **One `objective_evidence` entry per criterion** in `testout_criteria`, each scored
  independently against that criterion's verb standard.
- `mastered` only where the student independently demonstrated *that* criterion with clear,
  unaided reasoning or working, correct code — and **`confidence: high` only when the
  demonstration is unambiguous and complete.**
- `partial` / `struggling` where understanding is incomplete, shaky, or leaning on the
  assessor. A wrong belief is recorded in the misconception ledger, not as a criterion status.
- `insufficient_evidence` where the assessor never got a substantive answer, in preference to
  guessing.
- `exercise_outcome.status` is `not_applicable` — a test-out is not an exercise — with a
  one-line summary of the verdict in the rationale.

The confidence rule is then enforced a second time in code, not left to the prompt:
`Summarizer` rewrites any `mastered` verdict below `high` confidence to `partial` for a test-out
session, and tags every event `assessment_mode: test_out`. **Only a high-confidence `mastered`
grants the exemption.**

The objective passes when every criterion in the rubric reaches that bar; the recording layer
rolls the per-criterion verdicts up deterministically and folds in the criteria mastered
earlier, so the extractor emits no objective-level pass/fail of its own. Resolutions of prior
misconceptions are emitted against their ledger ids — one clear correct demonstration resolves
one, and a misconception the assessor never substantively probed is never resolved.

The pipeline's **warm-up floor is one human turn**, as for every kind.

## 6. Notes for managers

- **A test-out is only as good as the criteria.** The rubric is assembled entirely from the
  objective's mastery criteria and the student's open misconceptions, so a vague criterion
  produces a vague assessment. The verb standards do the rest of the work; see
  [authoring-learning-objectives.md](../authoring/authoring-learning-objectives.md).
- **Failing costs the student nothing but time.** A non-pass records `partial` / `struggling`
  evidence like any other session, and any *new* wrong belief goes in the ledger where a mentor
  can pick it up.
- **It is not a shortcut around a misconception.** An open misconception linked to the
  objective blocks mastery however well the criteria go, and the assessor is required to probe
  it without naming it.
