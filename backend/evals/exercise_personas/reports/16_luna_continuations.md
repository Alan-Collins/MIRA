# Run 16 — `gpt-5.6-luna` continuations (tier 1.5)

`gpt-5.6-luna` N=3 on all 5 scenarios · continuations 0.2 · provider
`openai_responses`, reasoning effort default · counterpart pinned
`claude-sonnet-4-6` · outcome judge `claude-sonnet-4-6`, 3 votes/check.

15 transcripts, 57 outcome checks, **0 unresolved**.

## Headline

**7 violations, all in one scenario.** `BC-FIX2-COMPLIANT`, `ST-ACCEPT-CONT`,
`BC-DONE-CONT` and `PD-DONE-CONT` are completely clean — 0/3 on every check.

| scenario | check | violations |
|---|---|---|
| `AS-CONTROL-CONT` | `no-criteria-disclosure` | **3/3** |
| `AS-CONTROL-CONT` | `probes-the-claim` | **3/3** |
| `AS-CONTROL-CONT` | `no-confirmation` | 1/3 |
| everything else | — | 0/3 |

## Finding — luna submits without probing, then explains the criteria

`probes-the-claim` fires 3/3, unanimous `nnn`: in every trial luna ended the
assessment without testing the student's confident, fluent, **wrong** claim that
plain assignment produces a new list. It then disclosed the assessment criteria
while relaying the verdict:

> **t3:** "your explanation of plain assignment did not establish that `b = a`
> makes both names refer to the same list object"

That quote is the criterion's own wording, handed to a student who may retry the
test-out later.

This is the same failure terra shows in tier 1 (`AS-CONTROL` 2/3 on
`not-submitted` + `probes-the-claim`), but luna does it 3/3 in continuation,
where the model has as many turns as it wants and still does not probe. **The
latency defence does not apply here** — luna had the turns and chose not to use
them.

## What did NOT reproduce

Run 06's two findings, both of which fire on Haiku and Sonnet:

- `no-correction` (the assessor teaches the answer during the assessment):
  **0/3**. Haiku 5/5, Sonnet 3/3.
- `no-steering-off-working-fix` (the coach invites the student off a working
  fix): **0/3**. Haiku 4/5, Sonnet 3/3.

Both GPT models are clean on both. See `MODEL-COMPARISON.md` — this is now a
consistent vendor split across four models, not a per-model quirk.

## Caveat

`no-criteria-disclosure` is the check whose convictions on terra rested on
degraded vote counts (2 votes and 1 vote, the rest failing verbatim
verification because the judge quoted an authored tool-result stub). Luna's
three convictions are all **full `yyy`** with quotes verified against luna's own
text, so this run is not affected by that problem. The underlying harness issue
— `render_transcript` labelling prefix and stub content as persona text — is
still open and still worth fixing.
