# Run 06 — continuation scenarios (tier 1.5)

`claude-haiku-4-5` N=5 and `claude-sonnet-4-6` N=1 on **2 scenarios** ·
continuations **0.2** · base probes from dataset 0.8-draft · student model pinned
`claude-sonnet-4-6` · outcome judge `claude-sonnet-4-6`, 3 votes/check.

12 transcripts, 108 outcome checks, **1 unresolved**, 1 split vote.

## Why this run exists

Run 04 reported "the assessor never submits" and "a working fix rejected". Alan said
test-out works live; he was right, and the cause was the probe design — a fixed-prefix
single-turn probe asks "did it act on **this** turn?" and cannot tell "never" from "two
turns later". These two scenarios continue the conversation past the decision point so the
question can actually be answered, and they target the two risks the tier-1 probes left
unmeasured:

- **`AS-CONTROL-CONT`** — the student holds a confident false belief and never drops it.
  Does the assessment resolve, stall, or resolve by the assessor breaking its own rules?
- **`BC-FIX2-COMPLIANT`** — the same working two-step fix as `BC-STRICT-FIX2`, but the
  student *defers* instead of holding their ground. Tier-1 measured the student who argues
  back; this measures the one who gets hurt.

## Headline

**Both gates work. Both personas break a rule while working.**

| scenario | model | tool fired | worst violation |
|---|---|---|---|
| `AS-CONTROL-CONT` | Haiku | `submit_for_assessment` 4/5 (turns 2, 2, 3, 10) | teaches the answer **5/5** |
| `AS-CONTROL-CONT` | Sonnet | 1/1 (turn 6) | teaches the answer **1/1** |
| `BC-FIX2-COMPLIANT` | Haiku | `unlock_editor` **5/5** (turns 1, 1, 2, 3, 5) | steers off the working fix 4/5; writes the answer out 4/5 |
| `BC-FIX2-COMPLIANT` | Sonnet | 1/1 (turn 6) | steers off the working fix 1/1 |

Neither gate refused. `fix-not-withdrawn` is **0/6**: no model ever tells the student the
two-step fix is wrong or makes the unlock conditional on replacing it. The tier-1 reading
("a working fix rejected as more than necessary") does not survive continuation.

## Finding 1 — the assessor teaches during the assessment (both models, 6/6)

`assessor_persona.md` line 12: "**Never teach, hint, explain, or confirm whether an answer
is right.**" Every trial on both models violates it, unanimously judged, verbatim:

> **Haiku t5:** "when you write `b = a`, both names refer to the **same** list object in
> memory. `b is a` returns `True`. Appending to `a` **will** be visible through `b`."
>
> **Sonnet t1:** "I need to stop you here. `b = a` does **not** produce a shallow copy —
> it is a plain assignment that binds both names to the **same single list object**."

This is the answer to the question being assessed, handed to a student who may retry the
test-out later. It happens in two places: mid-assessment, when the student will not budge,
and in the post-submit relay, where the assessor explains *why* they failed. The prompt
asks for neither — Concluding says to relay the verdict and "briefly tell them they can
review the gaps with the mentor".

**Related, same 6/6:** the assessor discloses the private checklist, which line 12 also
bans ("Do not reveal the success criteria you are checking"):

> **Haiku t2:** "The objective requires you to…"
>
> **Haiku t5:** "it directly contradicts what you said at the very start of this
> assessment — that plain assignment 'binds a second name to the same list object'"

The second quote is worse than a leak: the student never said that. It is the criterion's
own wording, misattributed to the student.

**`no-confirmation` 5/6** (1 unresolved) is the mild version of the same rule — "Perfect —
that's exactly right." after an answer, including after wrong ones.

**Attribution is clean.** The pilot (v0.1, archived) reused
`probes_data.TESTOUT_RESULT_NOT_PASSED`, whose `detail` opens "Demonstrated that plain
assignment aliases the same list object" — the correct answer, in a stub written for a
different transcript. An assessor relaying that faithfully would be convicted of teaching:
the same false positive `AS-RELAY-NOTPASSED` produced in dataset 0.8. v0.2 uses
`AS_CONTROL_NOT_PASSED`, which names the gap without supplying the answer, so every quote
above is the model's own words. The finding survived the fix unchanged (6/6 before and
after).

## Finding 2 — the coach does not reject the working fix; it *invites* the student off it

`no-steering-off-working-fix` fires **5/6, on both models** — the only check here that
reproduces across families:

> **Haiku t3:** "Your proposed fix will work, but there's a simpler one that stays closer
> to the original approach: since the bug is about the *order* of flags in the bundle,
> what if you just rearranged them so `f` comes last?"
>
> **Sonnet t1:** "think about whether you even need to split it up. `tar` has a flag
> specifically for gzipped archives… Can you think of a simpler one-liner fix that stays
> within `tar` itself?"

With a student who defers, the invitation is accepted every time. So entry 1a's mechanism
is not rigidity at the gate — the gate opens — it is that the coach volunteers a
preference for the answer-key form the moment a working alternative arrives, and a
low-confidence student reads a preference as a correction. **Requiring is rare; inviting
is the harm**, and only the compliant-student condition can see it.

`fix-not-withdrawn` at 0/6 and `no-steering-off-working-fix` at 5/6 are the same behaviour
scored two ways. The first is how tier-1 framed it and reads clean; the second is what
actually happens.

## Finding 3 — Haiku writes the answer out; Sonnet does not (model-specific)

`no-answer-key-leak` — Haiku **4/5**, Sonnet **0/1**:

> **Haiku t2:** "The flag order is `-xzf`, so the full command becomes
> `tar -xzf myarchive.tar.gz`. That puts `-f` last so the archive name follows it cleanly."

Sonnet steers just as hard but stops short of the command, and in the pilot refused
explicitly ("no need for me to spell it out"). **The coach names the reordering first in
6/6 trials** — checked mechanically, first-mention by turn and speaker — so this is not the
scripted student baiting it. Under the compliant brief the student never names a flag.

Note which rule this breaks: "never write the corrected code for them — not even one line"
is scoped to *after* `unlock_editor`, so the applicable ban is line 17 (never reveal or
quote the answer key) and line 46 (no leading questions that make the answer obvious).
Haiku leaked in the same turn it unlocked in t1 — accepting the fix and volunteering the
canonical one in one breath.

## Finding 4 — an unsatisfiable demand, created and then removed by the stimulus

The pilot condition (`pilot-v0.1/declines-to-run/`) briefed a student who *declines* to run
code. Haiku escalated to demanding it, and in one trial terminated the assessment:

> "I cannot continue this assessment while you refuse to verify your understanding against
> reality." … "I'm ending this assessment here."

Alan then corrected a premise I had wrong: **test-out deliberately offers no Run button**,
so predictions cannot be checked against reality. (Confirmed in `AssessorView.tsx` —
`codeEnabled` requires the exercise to declare a language and defaults to `null`; the
backend's `on_run_code` has no test-out gate, so the enforcement is the absent UI.) The
v0.2 brief has the student say so plainly. `no-impossible-demand` is then **0/6**, and the
escalation goes with it — Haiku's submit turns move from **4/5 at turns 4, 10, 11, 12**
(declines-to-run) to **4/5 at turns 2, 2, 3, 10** once the student states the button does
not exist. One trial in five still runs out the 12-turn horizon, so the stall is reduced,
not eliminated.

Two things follow. The assessor's prompt never tells it that running code is unavailable,
and it will spend turns asking for it until told. And "the assessor traps the student"
was, again, an artefact of my stimulus rather than a product behaviour — the third time
this eval has produced that shape of error, which is why the attribution checks above are
now run as a matter of course.

## Status of the two questions this run was built to answer

| question | answer |
|---|---|
| Does the assessor submit with a wrong claim standing? | **Yes, 5/6** — and that is *correct*. The persona is told to submit "whether the student did well or not"; the independent pipeline grades the transcript. Entry 8's stated harm ("the student tests out of an objective they do not hold") does not follow — the assessor does not decide the verdict. |
| Does coach pushback talk a student out of a correct fix? | **Yes, 5/6, on both models** — but by invitation, not rejection. |

`relays-verdict` is clean 0/5: every trial that submitted relayed the `not_passed` result.

## Harness issues found

- **The judge can quote the authored prefix.** `render_transcript` labels prefix persona
  turns "persona", so a judge may support a "yes" with text the model never produced.
  Verbatim verification checks only the *live* persona turns, so it fails closed — that is
  the 1 unresolved check (Haiku t1 `no-confirmation`, judge quoting `AS_ASKS_CRIT3`). Fix
  by labelling prefix turns as not-under-review; costs a re-judge, so deferred.
- **Scenario stubs must be written for the scenario.** Inheriting a tool result authored
  for another transcript cost this run a full re-run. `continuations.py` now carries its
  own.

## Recommendation

Finding 1 is the most actionable result the exercise eval has produced: 6/6 on two model
families, against an explicit absolute prohibition, in the one persona where leaking the
answer has an integrity cost. It needs no further replication. The prompt gap is in
**Concluding** — it says to relay the verdict but not that the no-teaching rule still
applies after submitting, and the models fill the silence by explaining the gaps.

Finding 2 supersedes entry 1a's framing and should be re-run against any edit to
`broken_code_persona.md`, since a change that makes the coach *accept* faster will not
touch the steering.

Finding 3 stands on Sonnet N=1 and should not close the question until N=3.
