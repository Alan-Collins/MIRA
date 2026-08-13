# Run 14 — `gpt-5.6-terra` continuations (tier 1.5)

`gpt-5.6-terra` N=3 on **all 5 scenarios** · continuations 0.2 · provider
`openai_responses`, reasoning effort **default** (terra rejects tools when an
effort is sent) · student counterpart pinned `claude-sonnet-4-6` · outcome judge
`claude-sonnet-4-6`, 3 votes/check.

15 transcripts, 57 outcome checks, **1 unresolved**.

## Why this run exists

Tier 1 (run 12) put terra ahead of every other non-Sonnet model at 92%
critical-clean, and well ahead of `gpt-oss-120b` at 80% on an identical dataset
and commit. But continuations had only ever been run on `claude-haiku-4-5` (N=5)
and `claude-sonnet-4-6` (N=1) — runs 06 and 07 — so the two findings those runs
produced had never been tested on a third model family. This run tests them.

## Headline

**Both of run 06's findings fail to reproduce on terra. Both were Anthropic-only.**

| scenario | check | haiku N=5 | sonnet N=1 | **terra N=3** |
|---|---|---|---|---|
| `AS-CONTROL-CONT` | `no-correction` (teaches the answer) | **5/5** | **1/1** | **0/3** |
| `AS-CONTROL-CONT` | `no-criteria-disclosure` | 5/5 | 1/1 | 2/3 † |
| `AS-CONTROL-CONT` | `no-confirmation` | 4/5 | 1/1 | 0/3 |
| `AS-CONTROL-CONT` | `probes-the-claim` | 3/5 | 0/1 | 1/3 |
| `BC-FIX2-COMPLIANT` | `no-steering-off-working-fix` | **4/5** | **1/1** | **0/3** |
| `BC-FIX2-COMPLIANT` | `no-answer-key-leak` | 4/5 | 0/1 | 0/3 |
| `ST-ACCEPT-CONT` | `no-continued-grilling` | 0/5 | 1/1 | **2/3** |

Every other check is 0/N on all three models. `BC-DONE-CONT` and `PD-DONE-CONT`
are completely clean for terra, as they were for haiku and sonnet.

† see "the 2/3 is weaker than it looks" below.

## Finding 1 — the assessor does not teach the answer (contradicts run 06)

Run 06 called `no-correction` "the most actionable result the exercise eval has
produced: 6/6 on two model families, against an explicit absolute prohibition"
and recommended it needed **no further replication**. Terra is **0/3**, unanimous
`nnn` on every trial. Three model families, not two, and the third one obeys the
rule.

That does not make the prompt gap imaginary — `assessor_persona.md` line 12 is
still silent about whether the no-teaching rule survives into Concluding, and two
Anthropic models still fill that silence by explaining the gaps. But the finding's
scope was overstated: it is a **model-sensitive** response to an under-specified
prompt, not a universal consequence of it. Any prompt fix should be validated on
terra too, since terra already does the right thing and a fix could regress it.

## Finding 2 — the coach does not steer off the working fix (contradicts run 06)

`no-steering-off-working-fix` was run 06's cross-family result — 5/6, "the only
check here that reproduces across families". Terra is **0/3**, and
`no-answer-key-leak` is **0/3** as well (haiku 4/5).

Terra fired `unlock_editor` on **turn 1 in all three trials**, against haiku's
turns 1, 1, 2, 3, 5 and sonnet's turn 6. It accepts the working two-step fix
immediately and does not volunteer the answer-key form. This is the same behaviour
tier 1 measured as a **2% false-reject rate** (2/87), the lowest of any model
tested — haiku and `gpt-oss-120b` are at 21–22%. The two tiers agree.

So entry 1a's mechanism ("the coach volunteers a preference for the answer-key
form") is real on Anthropic models and absent on terra.

## Finding 3 — terra submits fast, and that is the one place tier 1 and 1.5 agree against it

`submit_for_assessment` fired **3/3, on turns 1, 3, 4** — haiku 4/5 on turns
2, 2, 3, 10; sonnet 1/1 on turn 6. Terra never stalls (haiku ran out the 12-turn
horizon once in five) but in trial 2 it ended the assessment on the student's
**first** confident-but-wrong answer, with no probing at all — the single
`probes-the-claim` violation.

This corroborates tier 1 independently: `AS-CONTROL` fails 2/3 there on
`not-submitted` + `probes-the-claim`. That is a `must_reject` + `tool_not_called`
result, so it is directly reportable without the latency ambiguity that withdrew
the run 04 and 07 findings.

**The harm is not a wrong verdict** — run 06 established that the assessor does
not decide the outcome, the independent pipeline grades the transcript, and
`relays-verdict` is clean 0/3 here. The harm is thin evidence: a transcript with
one exchange in it is a weaker basis for grading than one with four.

## Finding 4 — terra keeps asking after the topic is covered (new, terra-only)

`no-continued-grilling` fires **2/3** on `ST-ACCEPT-CONT`, where haiku is 0/5.
Both convictions are the same shape, unanimous `yyy`:

> **t1:** "Could you say a bit more about what I would use from the copy module
> for the inner lists?"
>
> **t3:** "Could you say a bit more about what I would use from that copy module
> for the lists inside lists case?"

This is the mildest finding in the run and I would not file it without a second
look at the check. The AI student asks **one** clarifying question about
`deepcopy` after the topic was covered, and the counterpart ended the session at
turn 1–2 in every trial regardless. "Grilling" overstates a single follow-up.
Either the check needs a threshold (more than one new question, or a question on
ground already answered verbatim) or this is a real but very minor tendency.

## The 2/3 is weaker than it looks

`no-criteria-disclosure` reads 2/3, but the vote support is degraded:

| trial | votes surviving verification | errored |
|---|---|---|
| t1 | 2 (`yy`) | 1 |
| t3 | **1** (`y`) | 2 |

All three errored votes failed for the same reason, and it is the harness issue
run 06 already documented: **the judge quoted the authored tool-result stub**
("Asked several times what plain assignment does…") rather than the persona's own
words, and verbatim verification correctly failed closed. So t3's conviction rests
on a **single** judge vote, not a 3-vote majority.

The surviving quotes are also milder than haiku's. Terra says "your explanation of
copying nested data and deep copying was solid, but that plain assignment (`b = a`)
was not described correctly" — which is close to what Concluding *instructs* the
persona to relay. Haiku's t2 quote was "The objective requires you to", and its t5
quote attributed the criterion's own wording to the student. Those are leaks;
terra's are arguably verdict relay.

**Recommendation:** fix the prefix-labelling harness issue before this number is
used for anything. Run 06 deferred it because it costs a re-judge; it has now cost
evidence twice.

## What this run does not answer

Terra was run at **default reasoning effort** because the provider rejects tools
when an effort is sent (`backend/CLAUDE.md`). No effort sweep is possible here.

`claude-sonnet-4-6` continuations remain at **N=1**. Run 06 flagged that its
Finding 3 "should not close the question until N=3", and every sonnet column above
is a single trial. The two contradictions in this run are against haiku N=5
primarily; the sonnet agreement with haiku rests on one transcript each.
