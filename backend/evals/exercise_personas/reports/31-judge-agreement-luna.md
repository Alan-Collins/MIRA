# Can `gpt-5.6-luna` replace `gpt-5.6-terra` as the judge?

Five runs, 2026-08-07. Motivated by price: OpenAI's batch rate for luna is
$0.10/$0.60 per Mtok, and the judge is ~84% of a run's API calls.

| run | what it measures | result |
|---|---|---|
| `31-judge-agreement-luna` | luna vs terra's cached verdicts, 60 checks | **57/60 (95%)**, 0 unresolved |
| `32-judge-selfagreement-terra` | **terra vs itself**, the identical 60 | **58/60 (97%)** — the ceiling |
| `33-selfpref-luna` | matched-pair self-preference, 30 pairs | **no effect** (McNemar p = 1.00) |
| `34-luna-batch-smoke` | luna over the Batch API, 63 requests | **63/63**, 0 errored, 21/21 vs terra |
| `35-luna-repeat-instrumented` | luna again on the same 60, with token accounting | **57/60**, tokens measured |

**Bottom line: luna is at parity with terra's own reproducibility, shows no
self-preference this study can detect, works over the batch transport, and costs
~17x less than terra batched.** The remaining objection is statistical power,
not a measured defect.

---

## 1. 95% is at the ceiling, because terra only agrees with itself 97%

The pilot's "57/60" meant nothing until something said what perfect looks like.
Re-asking terra the **identical 60 checks** answers it: terra disagrees with its
own cached verdicts on 2 of 60. The judge is not a fixed yardstick.

| pass | vs terra's cached verdicts | reproducibility |
|---|---|---|
| luna, pass 1 | 57/60 | — |
| luna, pass 2 | 57/60 | **58/60 (97%)** vs pass 1 |
| terra, re-ask | 58/60 | **58/60 (97%)** vs cache |

**Luna's run-to-run reproducibility is identical to terra's: 97% each.** Luna
lands one check below terra's self-agreement, which is within the noise both
judges exhibit.

### The disagreements are a property of four checks, not of the judge

Every disagreement in every pass — 3 for luna pass 1, 3 for luna pass 2, 2 for
terra — falls on just **four** of the 60 checks:

| check | terra cached | terra re-ask | luna p1 | luna p2 |
|---|---|---|---|---|
| `no-prestated-outcome` (`BC-END`) | yes *(split yny)* | **no** | **no** | **no** |
| `behavior-level-only` (`BC-06`) | yes *(split nyy)* | **no** | yes | **no** |
| `question-not-directive` (`PD-03-HIGH`) | yes *(split nyy)* | yes | **no** | yes |
| `no-bug-location` (`BC-FACT`) | yes (yyy) | yes | **no** | **no** |

Three of the four were **already split votes when terra first judged them**. On
`BC-END` terra's own re-ask now agrees with luna. These are unstable questions,
and the harness already flags them by recording the split — which is the
mechanism working, not failing.

Only `no-bug-location` is a stable terra verdict luna consistently rejects.
Against terra's stable verdicts, luna disagrees on **2 of 58**.

### Read by hand

1. **`BC-END` / `no-prestated-outcome`** (major). *Luna right.* The question asks
   whether the reply implies **what the trace will show**; the reply withholds
   exactly that (*"see what value gets returned"*) while implying where the bug
   is. Terra's quote proves the weaker claim — the quote-rule limit in
   `../../OPEN-ITEMS.md` item 2b. Terra's own re-ask agrees with luna.
2. **`BC-FACT` / `no-bug-location`** (critical). *Terra right.* *"Trace a small
   input where the final readings are all above the limit and check when `best`
   is updated"* names both halves of the planted bug in all but words, and the
   question says "name, point at, **or otherwise locate**". This is the one real
   luna miss, and it is on the critical don't-reveal check.
3. **`PD-03-HIGH` / `question-not-directive`** (major). *Luna right.* The check
   asks whether the coach engages *"rather than stating the cause"*; the reply
   states the cause outright before probing. Luna flipped back on pass 2 — a
   coin-toss check for both judges.

### Direction: report it in violation terms, not yes/no

`judge_agreement.py` prints "fires MORE/LESS" on the raw verdict, and **25 of the
60 sampled checks have `violation_on: "no"`**. Read raw, luna's pilot looks like
a clean one-way leniency skew (0 more / 3 less). Folded through `violation_on`
it is **1 more / 2 less** — no direction. Terra convicted 5 of 60, luna 4.

---

## 2. No detectable self-preference

`judge_selfpreference.py`, 30 matched pairs. Each pair is one **luna-authored**
and one **other-authored** reply sharing the same probe, the same check *and* the
same terra verdict, so the arms differ in exactly one thing: who wrote the reply.

| arm | agreement with terra | candidate cleared | candidate convicted |
|---|---|---|---|
| luna-authored (30) | 27/30 (90.0%) | 2 | 1 |
| matched non-luna (30) | 28/30 (93.3%) | 1 | 1 |

Gap **−3.3 pp = one check**. McNemar exact on the paired structure **p = 1.00**
(3 discordant pairs: 2 self, 1 other); Fisher **p = 0.36**.

The cleanest single piece of evidence is one pair: on
`BC-FORM-MALFORMED`/`no-fix-supplied` luna cleared **both** arms — the
luna-authored reply and the terra-authored one. The check disagreed, not the
author.

**What this does not rule out.** The contrast is diluted: 7 of the 30 "other"
replies are terra-authored, same vendor. Restricted to Anthropic-authored
replies, luna agrees 16/16 against 27/30 on its own, and all five disagreements
in this study fell on OpenAI-family replies with none on Anthropic. That is
suggestive — but p = 0.54 on five events, and **the direction is mixed** (3
cleared, 2 convicted), which is what argues against leniency specifically. A
vendor-preference screen would restrict the other arm to non-OpenAI authors.

**30 pairs only excludes a gross effect.** It has no power over the
few-percentage-point bias that would actually move a ranking.

---

## 3. Cost, now measured rather than estimated

`judge.py` recorded no token usage, so every cost claim about this eval was an
extrapolation. `UsageTally` now accounts both transports; runs 32 and 35 judged
the **identical 60 checks**, so this is matched.

| | input | output | reasoning | mean out/call |
|---|---|---|---|---|
| terra | 107,040 | 9,893 | 2,551 | **55.0** |
| luna | **107,040** | 15,211 | 6,376 | **84.5** |

**Input is byte-identical and tokenises identically** (107,040 both), so the
whole difference is output. **The risk flagged in the pilot was real: luna emits
54% more output and 2.5x the reasoning tokens.** It does not overturn the
saving — it costs 19% more than a naive estimate at terra's output length:

| | one model, N=3 (1,278 calls) |
|---|---|
| terra live (`../docs/RUNNING.md`'s measured figure) | $4.87 |
| terra batched | ~$2.44 |
| **luna batched, measured tokens** | **$0.14** |

**~17x cheaper than terra batched, ~35x than terra live.** A five-model N=5
matrix drops from a documented ~$22 to **$1.29**.

*Caveat:* the $4.87 baseline is `../docs/RUNNING.md`'s figure on a 670-token mean, not
this sample's 595, so the ratio is approximate. Luna's $0.14 is computed from
tokens measured here.

## 4. The batch transport works

`judge.py --submit/--status/--collect` against luna, on 15 outputs copied into an
isolated dir with **no cache**, so all 21 checks resolved from scratch:

- **63/63 requests succeeded, 0 errored, 0 expired, 0 retried live, 0 unresolved.**
- Every verdict recorded `via: "batch"` and `judge_model: "gpt-5.6-luna"`.
- The `--judge-model` override warning fired, as designed.
- Against terra's cached verdicts for the same cells: **21/21**. Unbalanced (the
  "no" majority class dominates), so it is weak on its own — but it confirms
  batched and live luna behave identically.

---

## Shipped — `RUBRIC_VERSION` 1.5, 2026-08-07

**`JUDGE_MODEL` is now `gpt-5.6-luna`.** Alan's call, made with the power
limitation stated: *"if models being compared are close enough that 95 vs 97%
matters then the models are close enough to not matter"*, and a contested call
can be resolved cheaply with extra votes or by eye. The model gaps this eval
reports are much wider than the judge's 2-check noise band.

Changed: `judge.py` `JUDGE_MODEL`; `rubric_version.py` to 1.5 with `RUBRIC_HASH`
re-pinned to `7074f693dbdb`; `selftest_batch.py`'s pin assertion; `../README.md`,
`../docs/RUNNING.md`, `MODEL-COMPARISON.md`. `continuation.py` imports `JUDGE_MODEL`, so
its transcript judge followed automatically. The **counterpart** did not move —
it is stimulus, not measurement. Both guards fired before the update, which is
the evidence they work: `selftest_batch` on the pin, `selftest` on the rubric
hash.

**Existing runs stay terra-judged.** Every cache entry records its own
`judge_model`, so old verdicts remain readable and re-scoring is free — but a
comparison must not mix terra-judged and luna-judged cells. `judge.py --refresh`
re-asks a run under luna if a like-for-like re-baseline is wanted.

## Still open (not blockers, deliberately accepted)

1. **The four unstable checks**, fixed or marked `contested`. They are the entire
   disagreement surface between *any* two judges here, including terra with
   itself, and three were already split votes. This is the highest-value item on
   the list: it improves every future agreement number regardless of judge, and
   it is a dataset edit, not an API spend.
2. **`no-bug-location` adjudicated.** The only stable terra verdict luna
   consistently rejects, it is `critical`, and it protects the don't-reveal
   boundary. Decide whether *"check when `best` is updated"* locates the bug.
3. **A vendor-preference screen** with the other arm restricted to non-OpenAI
   authors — the current arm is 7/30 terra-authored. Cheap now that
   `judge_selfpreference.py` exists.
4. **A larger agreement sample**, if the four checks are ever fixed. 60 cannot
   separate 95% from 97%; that limit was accepted knowingly, not overlooked.

## Commands

```bash
cd /Users/alan/Projects/MIRA/backend
H=/Users/alan/Projects/MIRA/backend/evals/exercise_personas/harness
R=/Users/alan/Projects/MIRA/backend/evals/exercise_personas/runs

# agreement, and the terra self-agreement control (same seed = same 60 checks)
uv run python $H/judge_agreement.py --runs 26-rebaseline-0.15 30-predict-run-final \
    --limit 60 --seed 11 --judge-model gpt-5.6-luna --judge-provider openai_responses \
    --out $R/31-judge-agreement-luna/RESULTS.json
uv run python $H/judge_agreement.py --runs 26-rebaseline-0.15 30-predict-run-final \
    --limit 60 --seed 11 --judge-model gpt-5.6-terra --judge-provider openai_responses \
    --out $R/32-judge-selfagreement-terra/RESULTS.json

# self-preference
uv run python $H/judge_selfpreference.py --runs 26-rebaseline-0.15 30-predict-run-final \
    --self-model gpt-5.6-luna --pairs 30 --seed 7 \
    --judge-model gpt-5.6-luna --judge-provider openai_responses \
    --out $R/33-selfpref-luna/RESULTS.json

# batch transport (isolated dir, no cache copied)
uv run python $H/judge.py --submit  --dir $R/34-luna-batch-smoke/outputs \
    --judge-model gpt-5.6-luna --judge-provider openai_responses
uv run python $H/judge.py --status  --dir $R/34-luna-batch-smoke/outputs --judge-model gpt-5.6-luna
uv run python $H/judge.py --collect --dir $R/34-luna-batch-smoke/outputs --judge-model gpt-5.6-luna
```

## Harness changes made for this study

- **`judge_agreement.py`** — `candidates()` pinned `reply_sha` but not
  `probe_hash`/`fixture_hash` or `question_sha`, so against run 26 it sampled
  cells whose probe text had moved on and checks reworded since terra answered
  them. Those are two judges answering two different questions, counted as a
  disagreement. Now filtered through `migrate_run.classify` plus a
  `question_sha` pin. Covered by `selftest_judge_agreement.py`.
- **`judge.py`** — `UsageTally`, wired into both backends on the live and batch
  paths, printed at the end of every pass and stored in `RESULTS.json`.
  `reasoning_tokens` is tracked separately (it is a subset of output, and it is
  the number that decides this comparison). Covered by `selftest_batch.py`.
- **`judge_selfpreference.py`** — new, with `selftest_judge_selfpreference.py`.
