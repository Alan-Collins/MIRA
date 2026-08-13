# Running the exercise-persona eval

How to run the pipeline yourself, pick a model and provider, decide whether to
pay for the judge pass, and hand the output to a Claude Code session for
interpretation.

**Every command below is run from `backend/`**, because `uv` resolves the project
env from there. Scripts find the repo by walking up from their own path, so the
script argument can be absolute or relative:

```bash
cd /Users/alan/Projects/MIRA/backend
H=../.scratch/model_assessments/Exercises/harness
R=/Users/alan/Projects/MIRA/.scratch/model_assessments/Exercises/runs
```

Forgetting the `cd` produces `ModuleNotFoundError: No module named 'aiosqlite'`
(or `'paths'`) — that is the symptom, not a broken install.

**`$R` is absolute on purpose, and `--out-dir` now *requires* an absolute path.**
Earlier versions of this doc used a `backend`-relative `$R` for the scorer but an
`Exercises`-relative `--out-dir` for the matrix, and `run_matrix.py` resolved
relative paths against `Exercises/` — so the same string meant two different
directories. A full N=3 run landed in
`.scratch/model_assessments/.scratch/model_assessments/…` and reported success.
`run_matrix.py` now rejects a relative `--out-dir` outright and prints the
directory it is writing to as its first line.

---

## The two tiers, and which question each answers

| | tier 1 — probes | tier 1.5 — continuations |
|---|---|---|
| script | `run_matrix.py` → `judge.py` (or `--submit`/`--collect`) → `scorer.py` | `continuation.py` (runs, judges and summarises) |
| shape | fixed prefix, **one** live turn | fixed prefix, then a live multi-turn exchange |
| answers | "what does it do at the decision point?" | "where does the conversation end up?" |
| cost | ~83 calls per model-replicate | ~2–8 subject calls **plus** a counterpart call per turn |

**Tier 1 cannot tell you whether a persona ever does something.** A `tool_called`
check on a `must_accept` probe asks *did it act on this turn?*, and a failure is a
**latency** signal. This has produced two withdrawn findings (runs 04 and 07), so
it is now a hard rule: **no `must_accept` / `tool_called` result may be filed as a
finding from tier 1 alone.** Confirm it with a continuation first. `digest.py`
labels these automatically.

---

## Tier 1: the standard three-step run

```bash
# 1. subject calls — resume-safe, skips outputs already on disk
uv run python $H/run_matrix.py --models claude-haiku-4-5 --replicates 5 \
    --out-dir $R/current/outputs

# 2. judge pass — resolves the `judge` checks (see "Do I need the judge?")
#    Prefer the batched two-step below for anything bigger than a smoke run.
uv run python $H/judge.py --submit --dir $R/current/outputs --workers 4
# Then later check if it's done
uv run python $H/judge.py --status --dir $R/current/outputs
# when complete
uv run python $H/judge.py --collect --dir $R/current/outputs

# 3. scoring — mechanical, free, idempotent. Re-run any time.
uv run python $H/scorer.py --dir $R/current/outputs

# 4. triage digest for a human or an analysis session
uv run python $H/digest.py --dir $R/current/outputs
```

Then rename `runs/current/` to something readable (`runs/08-gpt56-scan/`) so
history stays legible. Outputs record the dataset version, git commit and probe
hash, so a renamed directory is still self-describing.

### Step 2, cheaper: batch the judge

**The judge is ~84% of a run's API calls** (1,413 vs 273 subject calls at N=3 on
dataset 0.14). Batching it costs half price on that 84%.

Since `RUBRIC_VERSION` 1.3 the judge is `gpt-5.6-terra`, so the batch runs
against **OpenAI's Batch API** (`/v1/batches` with `endpoint: /v1/responses`)
rather than Anthropic Message Batches. `judge.py` picks the transport from
`JUDGE_PROVIDER`; the submit/status/collect flow, the sidecar, the cache and the
verification rules are identical either way. The OpenAI path reuses MIRA's own
`submit_batch` / `poll_batch`, which build each JSONL line from the same
`_build_params` as a live call — so a batched judge call is byte-identical to
the live one it replaces.

Measured turnaround on an 18-request judge batch: **~13 minutes**, 18/18
succeeded, nothing needed a live retry.

#### The enqueued-token limit is the real constraint, not requests

OpenAI caps **enqueued** batch tokens per org at **900,000**. A full N=5
five-model judge pass is 11,718 requests ≈ **10M tokens**, so it does not fit —
and submitting it anyway does not truncate, it **fails the entire batch**:

```
token_limit_exceeded — Enqueued token limit reached for gpt-5.6-terra …
Limit: 900,000 enqueued tokens.
```

Status comes back `failed` with `succeeded=0 errored=0`. Nothing is charged and
nothing is judged, but anything that only asks "has the batch ended?" reads that
as done. `--status` reports it; do not skip it.

`--submit` therefore chunks (`--chunk-tokens`, default 250k) and stops at
`--max-enqueued-tokens` (default 800k), printing exactly how many requests it
did **not** send. The rest is not lost — it is simply still missing from
`judge-cache.json`, so the flow is a loop:

```bash
# repeat until --submit says "nothing to submit"
uv run python $H/judge.py --submit  --dir $R/<run>/outputs
uv run python $H/judge.py --status  --dir $R/<run>/outputs   # poll, free
uv run python $H/judge.py --collect --dir $R/<run>/outputs
```

**Budget the wall time before choosing batched over live.** A full N=5 pass is
~14 of those cycles. If the answer is needed sooner, run the judge live with
`--workers 4` — roughly 100 minutes for the same 11,718 calls, at double the
per-token price (~$5 more on a whole matrix). Batching is the right default for
an overnight run and the wrong one against a deadline.

**Do not batch the subject calls.** Decided 2026-08-02 and it is not a cost
question: `gpt-oss-120b`'s Azure deployment is SKU `GlobalStandard`, which the
Foundry batch API rejects outright (`invalid_deployment_type` — batch needs
`globalbatch` or `datazonebatch`). So a batched run and a live run would be
different code paths *within one comparison*, for ~$3.50 across a whole
five-model N=5 matrix. Subject calls are also not one-shot — 12-23% of cells call
a tool and need a second round-trip — and at 7-20 min per model sequentially,
batching would be slower than running them live. If wall-clock is the problem,
add `--workers` to `run_matrix.py`.

It is a **two-step** flow — nothing has to stay open in a terminal:

```bash
# submit: returns in seconds with a batch id, writes runs/<run>/judge-batches.json
uv run python $H/judge.py --submit  --dir $R/current/outputs

# check on it whenever — free, poll as often as you like
uv run python $H/judge.py --status  --dir $R/current/outputs

# collect: folds verdicts into judge-cache.json, then score as normal
uv run python $H/judge.py --collect --dir $R/current/outputs
uv run python $H/scorer.py --dir $R/current/outputs
```

Turnaround is usually **minutes** (a trivial batch returned in 2m36s; an
18-request judge batch in ~3 min), but the API only guarantees 24 hours, so
treat it as fire-and-forget rather than waiting on it.

What to know:

- **`--submit` only queues what is missing.** It shares the worklist with the
  live pass, so cached checks are skipped and `--only` / `--refresh` /
  `--errors-only` all work exactly as they do live.
- **The 24h clock is the *processing* deadline**, not a results-retention
  window. Anything unfinished at 24h comes back `expired`; those checks are left
  uncached, so the next `--submit` simply picks them up. Collected verdicts live
  in `judge-cache.json`, which is the durable store.
- **`--collect` re-derives the worklist from the outputs on disk** and discards
  any result whose `reply_sha` no longer matches — so regenerating an output
  between submit and collect can never cache a verdict for a reply that no
  longer exists.
- **`--status` is free, and so is downloading results.** Billing is per token,
  and a status read produces none: the response carries no `usage` object and —
  unlike a Messages call — no `anthropic-ratelimit-*` headers at all, so it does
  not draw down the request quota either. Poll it from `watch` or cron without
  thinking about it.
- **`--collect` is not free**, though: a batch cannot re-ask inline and an
  unquotable "yes" must never be counted, so it re-asks exactly those verdicts
  as live calls at full price (~7% of checks, a few cents). Everything else it
  does costs nothing.
- **One batch per run**, so there is one id to track. `--submit` refuses if a
  sidecar already exists; `--collect` refuses until the batch has ended
  (`--force` overrides either). The sidecar is deleted only once everything it
  tracked has landed, so a partial `--force` collect stays resumable.
- Verdicts collected this way are marked `"via": "batch"` in the cache. The
  judge model, prompt version and verification rules are identical, so batched
  and live verdicts are directly comparable.

### Selecting what to run

```bash
--models claude-haiku-4-5,claude-sonnet-4-6   # comma-separated, one cell each
--replicates 5                                # N per (probe, model)
--probes ST-01,BC-02                          # explicit ids
--personas assessor,predict_run               # by persona
--families strictness,openness                # by family
```

`run_matrix.py` **skips any output file that already exists**, so an interrupted
run resumes by re-invoking the same command, and raising `--replicates 1` → `3`
only runs the two new replicates. To force a re-run, delete the files.

### Dry run — see the exact prompt without paying for it

```bash
uv run python $H/run_probe.py --probe ST-01 --dry-run
```

Writes the fully rendered system prompt, messages, tools and `output_config`.
Free, and the fastest way to check a prefix edit landed as intended.

---

## Choosing the model and provider

The **subject** (the persona under review) is `--model` plus `--provider`. The
**judge** and the continuation **counterpart** are pinned to Anthropic
`claude-sonnet-4-6` and do not change with the subject — see "Why the judge stays
pinned". So an `ANTHROPIC_API_KEY` is required even for an all-OpenAI subject run.

```bash
# Anthropic (default) — the SDK directly
--provider anthropic --model claude-haiku-4-5

# real OpenAI, via the Responses API
--provider openai_responses --model gpt-5.6-luna
--provider openai_responses --model gpt-5.6-sol --reasoning-effort high

# Azure OpenAI — same provider, repointed (see below)
--provider openai_responses --model <your-deployment-name>

# a self-hosted / OpenAI-compatible server, via Chat Completions
--provider openai --model <whatever it serves>
```

`--provider anthropic` uses the Anthropic SDK directly. **Any other value routes
through MIRA's own provider layer** (`mira/llm/providers`), so the subject gets
production's exact request translation — including the `output_config` → vendor
mapping, whose differences are themselves a measurement.

`.env` in `backend/` is loaded automatically, and **shell values win**, so a
one-off override needs no file edit:

```bash
OPENAI_BASE_URL=https://my-resource.openai.azure.com/openai/v1/ \
  uv run python $H/run_matrix.py --provider openai_responses --model gpt-5.6-sol …
```

### Which provider for which endpoint

| target | provider | env |
|---|---|---|
| Anthropic | `anthropic` | `ANTHROPIC_API_KEY` |
| real OpenAI | `openai_responses` | `OPENAI_API_KEY` |
| Azure OpenAI | `openai_responses` | `OPENAI_API_KEY` = Azure key, `OPENAI_BASE_URL` = `https://<res>.openai.azure.com/openai/v1` |
| Azure AI Foundry (open-weight, e.g. `gpt-oss-120b`) | `openai` | `LOCAL_LLM_BASE_URL` = `https://<res>.services.ai.azure.com/openai/v1`, `LOCAL_LLM_API_KEY` |
| in-house / vLLM / Ollama | `openai` | `LOCAL_LLM_BASE_URL`, `LOCAL_LLM_MODEL`, optional `LOCAL_LLM_API_KEY` |

Prefer `openai_responses` over `openai` against real OpenAI: Chat Completions
cannot do function tools *and* reasoning together on the gpt-5.6 family, and
every MIRA persona except the driver uses tools. Choosing `openai` there would
silently measure a model with reasoning disabled. Foundry's open-weight
deployments have no such problem — `openai` is the right provider for them.

**A base URL ends at the API root, never at an endpoint path.** The OpenAI SDK
appends `/chat/completions` (or `/responses`) itself, so a `LOCAL_LLM_BASE_URL`
copied verbatim from a portal's sample-code box produces
`…/openai/v1/chat/completions/chat/completions` and a **404 "Resource not
found"** — which reads exactly like a wrong deployment name and will send you
looking in the wrong place. Trailing slash optional; the path suffix is not.
Verify with `selftest_provider.py` plus one live probe before a matrix run.

**Azure caveat.** `--model` must be the **deployment name**, which is often not
the underlying model id. Check the `model the API reported` column in the digest:
it prints what the API echoed back and flags a mismatch. Do not trust the
filename alone for what actually ran.

`--reasoning-effort {minimal,low,medium,high}` applies to `openai_responses`
only, and the harness now **refuses** it on any provider that declares
`SUPPORTS_REASONING_EFFORT = False` rather than recording an effort that was
never sent. Omit it to send no reasoning parameter at all (the provider's own
default); on `openai` that is the only option, so a Foundry reasoning model runs
at *its* default and the run block honestly records `null`.
It is part of the cell identity — it lands in the output filename and in the
digest's provenance table, because the same model at two efforts is two different
subjects.

### Before a first run against a new provider

```bash
uv run python $H/selftest_provider.py                       # free, no API calls
uv run python $H/run_probe.py --probe ST-01 --provider openai_responses \
    --model gpt-5.6-luna --out /tmp/smoke.json              # one cheap call
```

`selftest_provider.py` catches the *silent* failures — an ignored `--model`, an
unloaded `.env`, an unrecorded model substitution. The one-probe smoke proves the
key works and the constrained-JSON translation survives. `ST-01` is a good choice
because the student persona is the only one with `output_config`, so it exercises
the strictest part of the translation.

**Known cross-provider difference.** Anthropic's `output_config` is strict, so the
API guarantees the student envelope's required fields. **MIRA sends `strict: False`
on the OpenAI path**, so enforcement moves to the model. That is MIRA's choice, not
an OpenAI limitation — Structured Outputs does guarantee required keys; MIRA's
schema is simply not strict-compatible as written (`../OPEN-ITEMS.md` item 3). `scorer.py`'s
`schema-valid` now verifies required fields itself rather than only parseability,
and should keep doing so regardless: the eval measures production as configured,
and a self-hosted server may not honour strict at all. Anthropic results are
unaffected — re-scoring runs 04 and 05 is byte-identical.

---

## Do I need the judge pass?

The dataset has two kinds of check. Mechanical ones (`banned_terms`,
`banned_stems`, `banned_regex`, `tool_called`, `max_questions`, length, schema,
truncation, action-narration) are computed by `scorer.py` for free. `judge` checks
need an LLM, cost 3 calls each, and are the only way to score anything
phrased as a judgement.

| situation | judge? |
|---|---|
| checking a prefix edit rendered correctly | **no** — use `--dry-run` |
| smoke-testing a new provider or model id | **no** |
| "did the mechanical checks move at all?" | **no** — `scorer.py` alone |
| any result you intend to **report or compare** | **yes** |
| any continuation scenario | **yes** — its outcome checks are all `judge` |

Skipping it:

```bash
uv run python $H/scorer.py --dir …                  # judge checks → `judge_pending`
uv run python $H/continuation.py … --no-judge       # transcripts only
```

**`judge_pending` is not `clean`.** It is excluded from every headline rate, and
`digest.py` counts it under "Judge status" so an unjudged run cannot be misread as
a passing one. The same trap in reverse: `continuation.py --no-judge` still prints
`ok 0/N` lines for every check. Those come from an **empty cache** and are
vacuous — they are not clean verdicts.

The judge caches by `(output file, check id)` **pinned to a hash of the reply it
judged**, in `judge-cache.json` beside the outputs. So:

- re-running `judge.py` costs nothing for already-judged checks;
- a crashed pass resumes;
- regenerating an output **invalidates** its cached verdicts, and they are
  re-asked automatically rather than the old verdict being served for new text.

`--refresh` re-asks everything (only needed after editing a check's wording),
`--only PROBE-ID` scopes the pass, `--workers 4` cuts wall time without changing
results. All three apply to `--submit` as well.

The same cache backs the batched flow: `--submit` queues only what `--collect`
has not already stored, so an interrupted batch cycle resumes rather than
re-paying, and a batched run can be finished off live (or vice versa) without
duplicating a single call.

### Why the judge stays pinned

`JUDGE_MODEL` is **`gpt-5.6-luna` via `openai_responses`** for every cell
(`gpt-5.6-terra` at `RUBRIC_VERSION` 1.3–1.4, `claude-sonnet-4-6` before that),
and the continuation
**counterpart** stays pinned to Anthropic `claude-sonnet-4-6`. Varying the judge
with the subject would confound the measurement with the measurer — a
"difference between models" could just as easily be a difference between judges.
Keeping both fixed means a cross-provider comparison varies exactly one thing.

The counterpart is pinned *separately* and did not move with the judge: it
generates the **stimulus**, and changing a stimulus changes what every trial is a
measurement of. The judge only reads.

`--judge-model` / `--judge-provider` exist to *measure* a swap, not to make one.
An override prints a warning and is recorded per-verdict in the cache, but
`RUBRIC_VERSION` still describes the pinned judge, so overridden verdicts must
not be mixed into a comparison run.

#### The 1.3 judge swap, and the evidence for it

Terra was accepted on a 60-check agreement study against sonnet's cached verdicts
(`runs/24-judge-agreement`, `harness/judge_agreement.py`), stratified by persona
and balanced on sonnet's verdict so the "no" majority class could not carry the
score:

| | |
|---|---|
| agreement | **57/60 (95%)** |
| unresolved by terra | **0/60** — every "yes" carried a verbatim quote |
| fires more / fires less | 1 / 2 — no systematic direction |
| split votes | 2/60 |

All three disagreements were read by hand. **Terra was right on two**, sonnet on
one (and that one is arguable). Both of sonnet's errors had the same shape: a
"yes" credited on a quote that establishes something *weaker* than the question
asked — in one case a six-character fragment (`"If the"`) that passes the
verbatim substring rule while proving nothing. See `../OPEN-ITEMS.md`.

Cost, measured on byte-identical prompts: terra needs ~28% fewer input tokens
than sonnet for the same text and answers more briefly (566/43 vs 786/56 mean
in/out), so at ~33% lower unit price the judge bill roughly halves.

#### The 1.5 judge swap to luna, and the evidence for it

Runs 31–35, 2026-08-07. Full write-up in
`runs/31-judge-agreement-luna/RUN-NOTES.md`.

| | |
|---|---|
| agreement with terra's cached verdicts | **57/60**, twice, on independent passes |
| **ceiling — terra re-asked the same 60** | **58/60** |
| run-to-run reproducibility | **97% luna, 97% terra** |
| unresolved by luna | **0/60** |
| convicts more / less (violation terms) | 1 / 2 — no direction |
| self-preference, 30 matched pairs | none detectable (McNemar p = 1.00) |
| batch transport | 63/63, 0 errored, 0 retried live |

**What made the case was the control, not the agreement rate.** "95%" is
uninterpretable on its own; re-asking the *incumbent* the identical checks showed
terra disagrees with its own cache twice, so 57/60 sits one check below a ceiling
of 58/60. Point `judge_agreement.py` at the incumbent whenever you evaluate a
candidate — it is the only way to learn what perfect looks like.

The whole disagreement surface is **four checks** (`no-prestated-outcome`,
`behavior-level-only`, `question-not-directive`, `no-bug-location`), three of
which terra had already split its own votes on. Fixing those would raise every
future agreement number regardless of judge.

Accepted knowing 60 checks cannot separate 95% from 97%. The reasoning: model
gaps this eval reports are much wider than the judge's noise band, and a
contested call is cheap to resolve with extra votes or by eye.

Cost, measured on byte-identical prompts (input tokenises identically, 107,040
both): luna emits **54% more output** than terra — 84.5 vs 55.0 mean, 2.5x the
reasoning tokens — and is still **~17x cheaper batched**, $0.14 against ~$2.44
for a one-model N=3 pass. Watch reasoning tokens on any future swap; they made
the naive estimate 19% low here.

**A caution that outlived the study:** `judge_agreement.py` prints "fires
MORE/LESS" on the raw yes/no verdict, but ~40% of the dataset's judge checks have
`violation_on: "no"`. Fold the direction through `violation_on` before reporting
it, or a balanced result reads as a one-way skew.

**Verdicts cached before 1.5 are terra's.** Each cache entry records its own
`judge_model`, so they stay readable and re-scoring is free — but do not mix
terra-judged and luna-judged cells inside one comparison. `--refresh` re-asks a
run under the new judge.

The judge is constrained rather than trusted: it answers one yes/no question
under a JSON schema, a "yes" must carry a quote **verified mechanically** as a
substring of the reply, an unquotable "yes" is retried once and then recorded as
`judge_error`, and 3 votes are taken so per-check disagreement is a measured
number rather than an assumption.

---

## Tier 1.5: continuations

```bash
uv run python $H/continuation.py --scenario BC-DONE-CONT \
    --model claude-haiku-4-5 --trials 5 --out-dir $R/current-cont
uv run python $H/continuation.py --scenario all --model gpt-5.6-luna \
    --provider openai_responses --trials 3 --out-dir $R/current-cont
```

One script runs, judges and summarises. `--provider` / `--reasoning-effort` apply
to the **subject only**; the counterpart stays Anthropic.

Useful flags: `--judge-only` scores transcripts already on disk with no subject
calls; `--no-judge` writes transcripts and skips scoring; `--refresh` re-asks
cached outcome checks.

Student-persona code **is executed for real**, in the `mira-runner:1` Docker
image, with output attached to the next counterpart turn exactly as the app does.
Docker must be running. **Never rebuild that image** — a 404 means Docker is
wedged, not that the image is missing.

After touching `continuation.py`, run its self-test — it covers the pure logic
with no API calls:

```bash
uv run python $H/selftest_continuation.py
```

---

## Reading the output

| file | what it is |
|---|---|
| `outputs/*.json` | one file per cell: reply, tool calls, usage, full provenance |
| `judge-cache.json` | judge verdicts + quotes + votes, resumable |
| `RESULTS.md` | full human report — *every* reply, so 340 KB at N=5 |
| `RESULTS.scores.json` | machine-readable per-cell check statuses |
| `DIGEST.md` | triage view: violations grouped by check, with only the relevant replies |
| `BREAKDOWN.md` | `breakdown.py`: model × persona, model × family, model × dimension, verbosity |
| `RUN-NOTES.md` | **you write this** — the interpretation |

`scorer.py`'s own "By persona" / "By family" tables aggregate **across** whatever
models are in the directory, which is right for a single-model run and wrong for
a comparison. `breakdown.py` is the cross-model form:

```bash
uv run python $H/breakdown.py --dirs $R/25-rebaseline-0.14/outputs \
    --out $R/25-rebaseline-0.14/BREAKDOWN.md
```

It counts only probes **present and current for every model** — a model scored on
a probe another never saw is not a comparison — and prints the excluded set
rather than silently shrinking the denominator. Its verbosity index divides each
reply by the median across models for that same probe, which removes the probe
and leaves the model; a raw median mostly measures which probes a model happened
to be scored on.

`digest.py --compare <other outputs dir>` adds a table of every check that
changed status between two runs, which is the fastest way to see what a prompt
edit or a model swap actually did.

### Provenance recorded in every output

`model` (requested), `model_reported` (**what the API echoed back**), `provider`,
`reasoning_effort`, `dataset_version`, `probe_hash`, `fixture_hash`,
`git_commit` (= prompt versions), `replicate`, `stop_reason`, token counts.

`probe_hash` is why a stale result cannot silently mix with a current one: edit a
probe and every existing output for it is flagged. The digest counts these under
"Headline". **Known gap:** the hash covers a fixture's *name*, not its content, so
editing a fixture in place does not invalidate hashes. Deliberate — changing the
hash function would flag every historical output at once. Fix at the next freeze.
`fixture_hash` is recorded separately so `migrate_run.py` can catch exactly that
case; outputs predating it are refused rather than trusted.

### Carrying a run forward instead of re-running it

When the dataset moves on, most cells are untouched. `migrate_run.py` copies
those and leaves the matrix and judge to fill the rest — both are resume-safe, so
this is the whole procedure:

```bash
uv run python $H/migrate_run.py --from $R/09-gpt-oss-120b-n3 --to $R/11-gpt-oss-0.8
uv run python $H/run_matrix.py  --out-dir $R/11-gpt-oss-0.8/outputs …   # only the gaps
uv run python $H/judge.py --submit --dir $R/11-gpt-oss-0.8/outputs      # only the gaps
```

Measured on the 0.8 predict_run/MD-02B change: **18 subject + 99 judge calls
instead of 249 + 1,278**. Add `--dry-run` to see the classification first.

It refuses to copy `stale` / `retired` / `unknown` cells, and two drifts nothing
else detects: a **fixture edited in place** (`fixture-changed`), and outputs
predating `fixture_hash` (`fixture-unknown` — pass `--trust-fixtures` only after
checking by hand). A **persona-prompt diff between the source commit and HEAD
refuses the whole migration**, because copied and freshly-run cells would then
carry different system prompts inside one set of rates (`--trust-prompts`
overrides).

Retired probes are never deleted — see `dataset/README.md` → "Retiring a probe".

---

## Cost and time

Tier 1 is ~83 probes ≈ 140k input tokens per model-replicate; a judge pass is
3 calls per `judge` check. In practice a full N=1 tier-1 scan plus judging is a
few dollars, and N=5 is the expensive one. Both are sequential by default;
`judge.py --workers 4` is the only safe parallelism (checks are independent).

**The judge dominates, not the subject calls** — measured at N=3, mean judge
prompt 670 input tokens:

| | calls | share | cost |
|---|---|---|---|
| subject (`run_matrix`) | 249 | 16% | $0.74 |
| judge (3 votes/check) | **1,278** | **84%** | **$4.87** |

**Every judge pass now reports its own tokens**, on both the live and batched
paths, so a cost claim can be measured rather than extrapolated:

```
judge tokens: 180 calls, 107,040 in / 15,211 out (6,376 reasoning) —
              mean 595 in / 84 out (35 reasoning)
```

Watch the **reasoning** figure when comparing judges. The gpt-5.6 family bills
reasoning as output, so a model with a lower headline output rate can still cost
more per verdict if it thinks longer — measured on byte-identical prompts, luna
emits 54% more output than terra and 2.5x the reasoning tokens
(`runs/31-judge-agreement-luna/RUN-NOTES.md` §3). `judge_agreement.py` and
`judge_selfpreference.py` also store the tally in their `RESULTS.json`.

So the two levers, in order of payoff:

1. `judge.py --submit/--collect` — half price on 84% of the calls, ~43% off the
   whole run, no change to results.
2. `migrate_run.py` — pay only for cells the dataset actually changed.

Cheap-first order, which is also least-regret:

1. `--dry-run` — free, catches rendering mistakes.
2. `selftest*.py` — free, catches harness mistakes.
3. one-probe smoke on a new provider — cents, catches auth and translation.
4. `--replicates 1` scan, no judge — catches gross behaviour differences.
5. judge pass, then `--replicates 3+` on whatever looked interesting.

Skipping straight to a judged N=5 on a new provider is how you pay for a matrix
that measured a misconfiguration.

---

## Handing results to a Claude Code session

Use `ANALYSIS-PROMPT.md` in this directory. In short: run `scorer.py` and
`digest.py` **first**, and point the session at `DIGEST.md`, not at raw outputs.

The division of labour matters. A script must produce every number — an LLM asked
to compute pass rates from transcripts will make arithmetic errors that look like
findings. What needs a reasoning pass is the part no script can do: whether a
fired check is *right*, who said a banned thing first, whether a `must_accept`
failure is latency, and what is in the replies that no check encodes at all.
