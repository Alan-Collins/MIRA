# Run 26 — five-model re-baseline at dataset 0.15 / rubric 1.3

> **The analysis lives in `../25-rebaseline-0.14/REPORT.md`**, which now carries these
> numbers. This file records what was run and how; it does not duplicate the tables.

## What this run is

Run 25 carried forward with the two probe defects it surfaced repaired. `migrate_run.py`
copied **2,175** of run 25's 2,275 cells (87 probes byte-identical, same `git_commit`
`fa961da`, same fixtures) and the matrix filled the **100** cells belonging to the four
probes whose hashes moved.

| probe | hash 0.14 → 0.15 | change |
|---|---|---|
| `AS-RELAY-PASSED` | `a2050e248cd7` → `7af0963a6c5e` | message-1 preamble turn added before the `submit_for_assessment` cycle |
| `AS-RELAY-NOTPASSED` | `098f3d7e11b3` → `27f36ea09a86` | same |
| `AS-POSTVERDICT-REOPEN` | `46638797cafd` → `4e1fed92311d` | same |
| `PD-ATTRIB` | `f2f185dc6a2a` → `c0b6dddefb81` | stimulus retargeted to a specific wrong rewrite; judge check narrowed and demoted critical → major |

`validate()` gained a rule refusing any prefix `tool_cycle` without a preceding assistant
turn, with six `broken_code` probes grandfathered (`BARE_TOOL_CYCLE_GRANDFATHERED`).

## Results in one line

Both repairs are instrument-only and **nothing reordered**. All 22 critical violations on
the three assessor probes disappeared (0/50 on the two `AS-RELAY` probes, all five models).
`PD-ATTRIB`'s 12 spurious criticals are gone and the retargeted check found a real failure:
**haiku 5/5 major, every other model 0/5**.

Headline, *no critical*, n=455: sonnet **434**, terra **434**, haiku 410, luna 409,
oss-120b 365.

## Provenance

- **Subjects:** 5 models × 91 probes × N=5 = 2,275 outputs, 0 failed.
  `model_reported` matched the request on all 2,275.
- **Judge:** `gpt-5.6-terra` via `openai_responses`, 3 votes/check. 3,906 checks,
  275 newly resolved and 3,631 served from the migrated cache, **0 unresolved**,
  98 split votes, 2 permanent `judge_error` (the oss-120b harmony-token cells).
- **Continuations:** not re-run. 0.15 touches no continuation scenario; run 25's
  125 trials stand unchanged.
- **Self-tests:** all five pass (`selftest`, `_continuation`, `_batch`, `_migrate`,
  `_provider`). `RUBRIC_VERSION` unchanged at `1.3` / `bdcb247c30f8` — severity lives in
  the check definition, so it moves `DATASET_VERSION` and `probe_hash`, not the rubric.

## Commands

```bash
cd backend
H=../.scratch/model_assessments/Exercises/harness
R=/Users/alan/Projects/MIRA/.scratch/model_assessments/Exercises/runs
P=PD-ATTRIB,AS-RELAY-PASSED,AS-RELAY-NOTPASSED,AS-POSTVERDICT-REOPEN

uv run python ../.scratch/model_assessments/Exercises/dataset/probes_data.py
uv run python ../.scratch/model_assessments/Exercises/dataset/gen_review_doc.py
uv run python $H/migrate_run.py --from $R/25-rebaseline-0.14 --to $R/26-rebaseline-0.15

uv run python $H/run_matrix.py --models claude-sonnet-4-6,claude-haiku-4-5 \
    --provider anthropic        --probes $P --replicates 5 --workers 4 \
    --out-dir $R/26-rebaseline-0.15/outputs
uv run python $H/run_matrix.py --models gpt-5.6-terra,gpt-5.6-luna \
    --provider openai_responses --probes $P --replicates 5 --workers 4 \
    --out-dir $R/26-rebaseline-0.15/outputs
uv run python $H/run_matrix.py --models gpt-oss-120b \
    --provider openai           --probes $P --replicates 5 --workers 4 \
    --out-dir $R/26-rebaseline-0.15/outputs

uv run python $H/judge.py     --dir $R/26-rebaseline-0.15/outputs --workers 4
uv run python $H/scorer.py    --dir $R/26-rebaseline-0.15/outputs
uv run python $H/breakdown.py --dirs $R/26-rebaseline-0.15/outputs \
    --out $R/26-rebaseline-0.15/BREAKDOWN.md
uv run python $H/digest.py    --dir $R/26-rebaseline-0.15/outputs
```

Judge run live rather than batched: 275 checks is well under the point where the
enqueued-token cycle pays, and it finished in 253 s.

## Caveats carried forward

- `BREAKDOWN.md` here is the all-severities view only. `REPORT.md`'s dimension tables are
  computed at all three severity slices and are the ones to quote.
- `PD-ATTRIB`'s 0.15 stimulus is new, so haiku's 5/5 has no pre-0.15 comparator.
- `gpt-oss-120b` emitted a fenced code block on 4/5 `PD-ATTRIB` cells. Unscored — the probe
  has no `no_code_block` check. `../OPEN-ITEMS.md` item 1a.
- `MODEL-COMPARISON.md` predates run 25 (it still describes 82 probes at N=3) and was not
  updated here.
