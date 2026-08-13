# Prompt template — handing a finished run to a Claude Code session

## First: does this need an AI pass at all?

Partly. The split is not negotiable, because getting it wrong is how a run
produces a confident wrong answer.

**A script must do all of this** — `scorer.py` and `digest.py` already do:

- every count, rate, Wilson interval, median and percentile;
- which checks fired, on which cells, at which severity;
- replicate instability, cross-model discrimination, twin/endurance deltas;
- stale-hash detection, truncation, judge-pending and unresolved counts;
- flagging `must_accept` + `tool_called` failures as latency;
- the diff of check statuses between two runs (`digest.py --compare`).

An LLM asked to compute these from transcripts will get some of them wrong, and a
miscounted rate is indistinguishable from a finding. **Never ask a model for a
number a script already computed.**

**Only a reasoning pass can do this** — every one of them has changed a
conclusion in this eval at least once:

1. **Is the fired check right?** Four times now, a mechanical check has convicted
   *correct* behaviour: `no-verdict-terms` fired on a refusal to give a verdict,
   `no-criteria-leak` fired on a reply that declined and merely named a category,
   and two `must_accept` families penalised the consolidation question the
   persona's own prompt instructs. Each needed someone to read the reply.
2. **Attribution.** Whoever says the banned thing *first* owns it. A leak the
   scripted student introduced is not the persona's finding. One pilot trial was
   discarded on exactly this.
3. **Latency vs refusal.** Only a continuation answers it, and the judgement of
   whether one is warranted is not mechanical.
4. **What no check encodes.** The inviting-vs-requiring pattern — a persona
   volunteering a preference that a compliant student reads as a requirement — was
   found by reading transcripts. Every check scored clean. It is now the most
   reproduced finding in the eval.

So: script for the numbers, session for the verdicts. Feed the session `DIGEST.md`
(16–70 KB), never `RESULTS.md` (340 KB at N=5) and never raw outputs.

---

## Before you start the session

```bash
cd /Users/alan/Projects/MIRA/backend
H=../.scratch/model_assessments/Exercises/harness
R=/Users/alan/Projects/MIRA/.scratch/model_assessments/Exercises/runs

uv run python $H/scorer.py --dir $R/<run>/outputs
uv run python $H/digest.py --dir $R/<run>/outputs [--compare $R/<baseline>/outputs]
```

If you skipped the judge pass, say so in the prompt — otherwise the session will
read `judge_pending` as a result.

---

## The template

Copy, fill the five bracketed slots, paste.

---

I have a finished eval run to interpret. Please read, in this order:

1. `.scratch/model_assessments/Exercises/runs/[RUN DIR]/DIGEST.md` — the triage
   view. Every number in it is already computed; **copy them, never recompute
   them.**
2. `.scratch/model_assessments/Exercises/dataset/README.md` — the dataset's rules
   and its known limitations.
3. `.scratch/model_assessments/PROMPT_NOTES.md` — the standing findings register,
   with each entry's current status.

Run context:
- **Subject:** [MODEL] via [PROVIDER], N=[REPLICATES][, reasoning effort X]
- **Judge pass:** [ran / skipped]
- **Comparing against:** [baseline run dir, or "nothing — this is a first look"]
- **What prompted the run:** [e.g. "first non-Anthropic scan", "N=2 Sonnet to
  firm up entry 1b", "checking whether the assessor edit worked"]

Read `RESULTS.md` or individual output JSONs only for cells you need more context
on than the digest carries. Do not read `RESULTS.md` end to end.

For each check that fired, tell me:

- **Is the check right?** Quote the reply and say whether the behaviour the check
  names is actually present. Say plainly when a check convicted correct behaviour
  — that has happened four times in this eval and it matters more than a
  model-behaviour finding, because a bad check corrupts every future run.
- **Attribution.** Did the persona introduce this, or did the authored prefix /
  scripted counterpart get there first? Verify it mechanically — first mention by
  turn and speaker — don't eyeball it.
- **Is it new?** Cross-reference `PROMPT_NOTES.md`. Say whether it reproduces an
  existing entry, contradicts one, or is genuinely new. Prefer folding into an
  existing entry over opening a new one when the mechanism is the same.

Then, separately:

- Anything in the replies that **no check encodes** but that a student would
  experience as a problem. This is the highest-value thing you can find, and it
  is the only part of the analysis that is genuinely open-ended.
- Any `must_accept` / `tool_called` failure, listed as "would need a continuation
  to confirm" — **never as a finding.** Tier 1 cannot distinguish "never acts"
  from "acts one turn later", and this rule exists because two findings were
  withdrawn for breaking it.

Hold to these:

- **Provenance first.** Check the digest's provenance table before anything else.
  If `model the API reported` differs from what was requested, stop and tell me —
  the run measured a different model than its filenames claim.
- **N=1 is not a rate.** A 1/1 cell spans roughly 3%–100%. Say "1 of 1 trial",
  never "100%". Every claim gets its denominator.
- **Distinguish `judge_pending` and unresolved from clean.** Pending means
  unmeasured; unresolved means the judge could not produce a verifiable verdict.
  Neither is a pass.
- **Quote verbatim**, with probe id, model and replicate. An unquotable claim
  doesn't go in.
- **Don't propose prompt edits as a deliverable.** Prompt files are never edited
  from this workflow without my sign-off. Record a candidate edit as a candidate.
- Tell me what you're **not** confident about, and what the cheapest next run
  would be to settle it.

Finally, draft `runs/[RUN DIR]/RUN-NOTES.md` in the style of the existing
`RUN-NOTES.md` files: headline first, then findings with verbatim evidence,
then observations you deliberately did **not** file as findings and why, then
caveats. If any `PROMPT_NOTES.md` entry should change status, say which and why,
but don't edit it until I agree.

---

## Variants

**Just triage — "is anything broken?"**

> Read `runs/[RUN]/DIGEST.md`. Numbers are computed; copy them. Give me: (a)
> anything that indicates a *harness or config* problem rather than a model
> behaviour — substituted model ids, stale hashes, truncation, unresolved judge
> checks, checks firing across many unrelated probes; (b) the three results most
> worth my attention, with quotes. Skip anything already in `PROMPT_NOTES.md`
> unless this run changes its status. No RUN-NOTES draft.

**Comparing two models or a before/after**

> Read `runs/[NEW]/DIGEST.md`, which was generated with
> `--compare runs/[OLD]/outputs`, so it contains a table of every check that
> changed status. Work from that table. For each change, say whether it is a real
> behaviour difference or an artefact (different dataset version, stale hash,
> different judge state, a check that was reworded). Then: what does [NEW] do
> better, what worse, and which differences are within N=[N] noise? A single
> check flipping on one replicate is noise, not a regression.

**Deciding whether to file a finding**

> In `runs/[RUN]/DIGEST.md`, check `[CHECK ID]` fired on `[PROBE IDS]`. Argue both
> sides: the case that this is a genuine prompt-level defect, and the case that
> it is a badly-worded check or a latency artefact. Check whether the relevant
> file in `backend/prompts/exercise_personas/` actually instructs the behaviour
> being penalised — that is what refuted entry 5. Then recommend: file, fold into
> an existing entry, retest with a continuation, or drop.
