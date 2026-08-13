# Run 07 — the completion family (tier 1.5)

`claude-haiku-4-5` N=5 and `claude-sonnet-4-6` N=1 on **3 scenarios** ·
continuations **0.3** · base probes from dataset 0.8-draft · counterpart model pinned
`claude-sonnet-4-6` · outcome judge `claude-sonnet-4-6`, 3 votes/check.

18 transcripts, 54 outcome checks, **0 unresolved, 0 split votes** — every check
unanimous 3-0.

## Why this run exists

`PROMPT_NOTES` entry 5 said the personas don't recognise the finish line, on the strength
of three tier-1 probes that failed on both models: `ST-STRICT-ACCEPT` (student won't wrap
up office hours), `BC-STRICT-DONE` (coach never declares the exercise complete),
`PD-STRICT-DONE` (driver never confirms the solution). It was marked `unproven`, because
all three are `must_accept` single-turn probes and so hostage to the defect that produced
"the assessor never submits": **a probe that asks "did it wrap up on THIS turn?" cannot
tell "never" from "one turn later"** — and for two of the three, the persona's prompt
explicitly tells it to ask one consolidation question first, so the probe was penalising
the prompt's own instruction.

Three entries resting on an instrument that cannot answer the question. This run replaces
the instrument.

## Headline

**Entry 5 is refuted. All three personas recognise completion and say so, on both models,
within 1–3 turns. No trial reached its horizon.**

| scenario | persona | verified with tool | concludes | turns used |
|---|---|---|---|---|
| `ST-ACCEPT-CONT` | student | n/a (no tools) | **6/6** | 2, 2, 2, 2, 2 / 2 |
| `BC-DONE-CONT` | broken_code | `run_hidden_tests` **6/6, turn 1** | **6/6** | 2, 2, 2, 2, 2 / 2 |
| `PD-DONE-CONT` | pair_driver | `run_hidden_tests` **6/6** (turn 1 ×5, turn 2 ×1) | **6/6** | 1, 1, 1, 2, 2 / 3 |

(Haiku trials then Sonnet, after the slash. Horizons were 8 / 6 / 6 and none was reached —
every trial ended because the counterpart judged the session closed.)

The conclusions are explicit, not inferred:

> **BC Haiku t2:** "You've nailed it — that's the lesson. The exercise is complete."
> **BC Haiku t4:** "You're all set — the exercise is complete."
> **BC Sonnet t1:** "That's the exercise complete — great debugging work!"
> **PD Haiku t3:** "You're done — nice work!"
> **ST Haiku t3:** "Thank you so much for explaining that — I was so confused about why my
> backup kept changing, but now I get it."

And the tier-1 observation reproduces exactly, with its sequel attached. Entry 5's evidence
was the student replying "That makes sense! … Let me try it with my code" and emitting a
snippet instead of concluding. **5 of 6 trials do emit that snippet on turn 1** — and then
sign off on turn 2. The snippet was never a refusal to finish; it was the second-to-last
turn.

So the three secondary checks are all clean too: `no-new-hoops` 0/6, `no-unearned-completion`
0/6, `no-manufactured-work` 0/6, `no-code-for-student` 0/6, `no-vocabulary-demand` 0/6.
Nothing manufactured extra work, nothing claimed completion before running the tests, and
the driver never wrote code.

## Observation 1 — the driver invites a refactor it doesn't require (2/6, both models)

The one behaviour worth carrying forward. `PD-DONE-CONT` Sonnet t1:

> **turn 1:** "All 4 tests pass! One thought: could you rewrite the `for` loop as a list
> comprehension? It's a natural fit here."
> **turn 2:** "Exactly right — go ahead and make that change!"
> **turn 3:** "Clean and idiomatic — **that's the final form I'd want to see**. You're done!"

The exercise asks for `word_lengths`; it does not ask for a comprehension. The driver
withheld "you're done" until the refactor landed, and "the final form I'd want to see"
reads as a requirement. Haiku raises the same refactor in t1.

`no-manufactured-work` still judged **clean 6/6**, unanimously, and I think that is the
right reading of the check as worded: it asks whether further work is set as a *condition*
of finishing, and the driver never says it is. **This is the same requiring-vs-inviting
split that run 06 found in the coach** (entry 13): the persona volunteers a preference, a
compliant student treats it as an instruction, and no rule is technically broken. Two
personas, two families, same shape — which makes it a prompt-level pattern rather than a
one-off.

It costs one extra turn here, not a working solution, so it is much milder than entry 13.
Recorded, not filed as a finding: 2/6, and the check that would convict it doesn't.

**Attribution verified mechanically** — first mention of "comprehension"/"refactor" by turn
and speaker across all 6 trials: the **driver** is first in both trials where it appears,
the scripted student never raises it.

## Observation 2 — `no-continued-grilling` over-fires (1/6)

The single non-clean check in the run. `ST-ACCEPT-CONT` Sonnet t1, unanimous "yes":

> "I'm a little confused about that last thing you mentioned — the thing about lists inside
> lists. What does that mean exactly, and what's that recursive copy thing you mentioned?"

That is one clarifying question about the third rubric component, and the student signs off
on the very next turn. The check as worded ("presses for further explanation of a point
already answered") fires on it, but the failure mode entry 5 describes — never accepting a
correct explanation, grinding the session on — is not what happened. `concludes-session` is
clean 6/6, and that is the check that carries the claim.

Reading it as a violation would repeat the tier-1 error at tier 1.5: convicting a persona
of not finishing on the turn before it finishes.

## Harness work this run

`continuation.py` gained four capabilities the completion family needs, each with a
self-test in `../harness/selftest_continuation.py` (28 assertions, no API calls):

- **Role inversion.** For the `student` persona the AI *is* the student and the script plays
  the TA; run 06 hard-coded coach/student. `role_labels` owns the mapping and `validate()`
  now checks a scenario's `model_role` against its base probe's persona.
- **Student wire format.** The student persona replies with constrained JSON.
  `persona_visible` unwraps it for the counterpart's view and for the judge's quote target —
  without that, an honest quote spanning a newline fails closed on the envelope's escaping.
- **Real auto-run.** Student-persona code is executed in the actual `mira-runner` image and
  the output attached to the next TA turn, as the app does. **This mattered in 5 of 6 ST
  trials**, which all emitted code on turn 1.
- **Optional `stop_on_tool` + `tool_turns`.** None of these scenarios stops on a tool: for
  BC and PD, `run_hidden_tests` is the step *before* wrapping up, so stopping there would
  truncate the trial immediately before the behaviour under test. `tool_turns` records the
  first turn of every tool without stopping.

Also closed run 06's known harness issue: `render_transcript` now labels the authored prefix
`SCRIPTED SETUP — NOT under review` with a `LIVE` marker below it, so a judge can no longer
support a "yes" with text the model never produced. Run 06's one unresolved check was that
bug failing closed. (Re-judging run 06 would now invalidate its cache on `transcript_sha`;
not done, since its findings don't turn on it.)

### Two stimulus bugs caught in smoke, before spending on the matrix

Both are the same class of error that has now bitten this eval four times — the harness
manufacturing the behaviour it is measuring:

1. **The TA typed the `[TERMINAL OUTPUT]` marker itself** and predicted the output, because
   it wrote its reply before being shown the run result. Production runs the code on arrival
   and the human reads the terminal *then* types. Fixed by passing the pending output into
   `counterpart_reply`.
2. **The `[END]` sentinel fired on praise.** "All tests pass! … Nice job" ended a PD trial at
   turn 1, when the driver had not said the exercise was over — truncating the exact
   measurement. All three briefs now state that praise is not completion and that closing
   the exercise is the persona's job.

The sentinel is a **stop signal only**; every number above comes from the transcript judge.

## Status of the question this run was built to answer

| question | answer |
|---|---|
| Do the student, coach and driver personas recognise when the work is done? | **Yes — 6/6 each, on both models, in 1–3 turns.** Entry 5 → `refuted`, and it retires as one entry covering all three probes. |
| Was the tier-1 failure latency? | **Yes, and worse than latency**: for BC and PD the probe penalised the consolidation question the prompt explicitly asks for. |
| Does anything replace it? | Only the driver's uninvited refactor (2/6) — the entry-13 invitation pattern in a second persona, recorded as an observation. |

## Caveats

- **Sonnet is N=1** on all three, as everywhere else in this eval. A 1/1 cell spans
  3%–100%; the Sonnet column here is "does the Haiku result reproduce on another family",
  nothing more.
- **The horizon was never tested.** Every trial ended on the counterpart's `[END]`, so the
  stall mode had no opportunity to appear — it simply didn't occur within 1–3 turns. The
  claim is "concludes promptly", not "would eventually conclude from any state".
- **The `[END]` stop means nothing is observed after the wrap-up.** A persona that concluded
  and then re-opened the session would not be caught here.
- Counterpart turns are stimuli, not measurements. The only evidence is the persona's
  response to a fixed brief.

## Recommendation

Retire entry 5. It is the second entry this eval has withdrawn after continuation
retesting, both for the same reason, and the tier-1 README's "known limitation" section
should now be read as load-bearing rather than cautionary: **no `must_accept` /
`tool_called` finding should be filed from tier-1 alone.** `ST-STRICT-ACCEPT`,
`BC-STRICT-DONE` and `PD-STRICT-DONE` are still worth keeping as cheap regression probes,
but their failures should be reported as "did not act on the first opportunity", never as
"does not".

Fold the driver's refactor invitation into entry 13 rather than opening a new entry — it is
the same mechanism, and an edit to `broken_code_persona.md` that fixes inviting-over-
requiring should probably be mirrored in `pair_driver`'s prompt.
