# Summarizer model assessment

A fixed, reusable eval for MIRA's `learning_evidence_extraction` pipeline: six contrived
office-hours transcripts plus two seeded-state overlays, with a citable answer key, so any
model or prompt change can be scored against the same bar.

**Current state:** Sonnet 4.6 on the committed prompt scores **zero violations across all
eight cells**. gpt-5.6-terra — the deployed model — was measured for the first time in run
05, on the six popup cells the transcript merge added plus two controls: no attribution or
`guided` failures, one suggestive misconception-suppression signal
([reports/05-popup-merge-terra.md](reports/05-popup-merge-terra.md)). Haiku 4.5 was dropped for summarization (decision, 2026-07-21) — see
[reports/PROMPTFIX-FINDINGS.md](reports/PROMPTFIX-FINDINGS.md), which carries the final
scoreboard and supersedes the baseline read in `reports/MATRIX-FINDINGS.md`.

## Read this first

| If you want to… | Go to |
|---|---|
| know what was concluded | `reports/PROMPTFIX-FINDINGS.md` (final), then `reports/MATRIX-FINDINGS.md` (baseline) |
| run something new | `harness/` and the recipe below |
| know why an expectation is what it is | `docs/TRANSCRIPT-RATIONALE.md` — the living spec, one entry per planted signal |
| read the transcripts as prose | `docs/TRANSCRIPTS-FOR-REVIEW.md` |
| understand the S1/S2/S3 seeded cases | `docs/SEEDED-STATE-CASES.md` |
| see raw model outputs from a past run | `runs/NN-*/outputs/` — **local only, not tracked** |

## Layout

```
harness/      the runnable eval — the only directory you edit to run something new
  fixtures_data.py   single source of truth: transcripts + answer keys
  seeder.py          fixtures_data -> seed/*.sql (also validates the fixture DB)
  run_extraction.py  one extraction call, model + thinking swappable. Calls the SDK
                     directly, bypassing LLMService, so it can set thinking at all —
                     which also makes it the reference for that translation
  run_matrix.py      cells x models x replicates, sequential and resume-safe
  scorer.py          outputs -> RESULTS.md (+ .scores.json)
  paths.py           shared path resolution
  seed/              generated SQL, one file per cell (regenerate, don't edit)
  fixture-db/        frozen DB the eval reads from
docs/         dataset spec, methodology, and the review that shaped the answer key
reports/      the two documents worth reading for conclusions
runs/         one directory per experiment, chronological — untracked, see below
```

Open follow-ups live in `../OPEN-ITEMS.md`, the single backlog for both evals.

**`runs/` is not tracked.** Raw output is regenerable from the harness, the
fixtures and the frozen fixture DB, and a matrix runs to megabytes; what is worth
keeping is the interpretation, and that lives in `reports/`.

## Running an experiment

Everything runs from `backend/` so `uv` picks up the right project. Scripts locate the repo
by walking up from their own file, so absolute paths work from anywhere.

```bash
cd backend
H=evals/summarizer/harness

# 1. Regenerate seeds after any fixtures_data.py edit (also runs the fixture-DB checks)
uv run python $H/seeder.py

# 2. Validate seeding without spending anything
uv run python $H/run_extraction.py --dry-run --conv-id eval-a-expert-s1 \
    --seed-sql $H/seed/seed-a-expert-s1.sql --out /tmp/dryrun.json

# 3. Run the matrix -> runs/current/outputs/ (resume-safe: existing outputs are skipped)
uv run python $H/run_matrix.py                          # all 8 cells x both models
uv run python $H/run_matrix.py --cells a-expert,a-novice --models claude-sonnet-4-6

# 4. Score it -> runs/current/RESULTS.md + RESULTS.scores.json
uv run python $H/scorer.py --dir evals/summarizer/runs/current/outputs --json

# 5. Name the run so the history stays readable
mv evals/summarizer/runs/{current,05-whatever-changed}
```

Full matrix: 56 calls, ~30 min, ~$2.60. A single A-cell rerun (the usual prompt-change
check) is 20 calls, ~$1.

## The fixture DB

`harness/fixture-db/mira-eval-base.sqlite` is a **frozen snapshot** of the app database,
copied to a throwaway working DB at the start of every run. The eval deliberately does
**not** read `backend/mira.sqlite`: doing so meant live course-authoring work could dirty
the baseline (any `learning_evidence_events` row silently converts base runs into seeded
runs) or drift the answer key (`fixtures_data.py` hardcodes exercise #2's topic and
criterion uids).

**Provenance:** taken from `.scratch/db_backup.sqlite` (2026-07-24), *not* from the current
`backend/mira.sqlite`, because it is closer to the state runs 01–04 were scored against.
Validated on install: both topic uids, all targeted criterion uids, and both
`expected_answers` lists match `fixtures_data.py`, and `learning_evidence_events` is empty.
`seeder.py` re-checks all of this on every invocation, so drift fails loudly rather than
silently rescoring.

**One known payload gap.** The exercise, its topics, and its criteria — everything the answer
key depends on — are identical to the July-21 runs. But the *secondary* objective list is
not: the runs saw 19, this DB yields 16. Three objectives approved on July 21
(`extglob-patterns`, `glob-square-brackets`, `tab-completion`) are absent from every DB still
on disk, so the July-21 payload is not exactly reproducible. The live DB is further away
still (16 shared + 4 objectives added by later course-authoring work). This only affects the
S3 secondary-objective-discipline signal, which asserts that *no* secondary-slug item ever
appears — it scored 56/56 clean and does not depend on which slugs are in the list. Criterion
scoring, misconceptions, and completion are unaffected.

To re-snapshot deliberately (e.g. to pick up a genuinely changed exercise), copy a clean app
DB over that file and run `seeder.py` — it will tell you if the answer key no longer matches,
at which point `fixtures_data.py` needs updating too. Note that re-snapshotting from the live
DB widens the payload gap above.

## Run history

| Run | Calls | What it tested | Report |
|---|---|---|---|
| `01-baseline-matrix` | 56 | Haiku 4.5 vs Sonnet 4.6, pre-fix baseline | `reports/MATRIX-FINDINGS.md` |
| `02-promptfix-a-cells` | 20 | Attribution-rules rewrite, A cells both models | `reports/PROMPTFIX-FINDINGS.md` |
| `03-sonnet-final-sweep` | 28 | Sonnet across all 8 cells after the quirk fixes | ” |
| `04-s2fix` | 3 | Incremental no-re-emit fix (commit `af5ddba`) | ” |
| `05-popup-merge-terra` | 26 | Popup merge (`7e5caa6`) on the deployed model | `reports/05-popup-merge-terra.md` |

## What did not come across from `.scratch/`

The eval was developed in `.scratch/model_assessments/summarizer/` before it was
tracked. Its `archive/` was left there rather than migrated, on the grounds that
nothing in it fed the current analysis: the phase-0 N=1 eval on a single real
transcript (superseded by the contrived dataset, though it is the only record of
Sonnet 5 and of thinking-enabled runs), the pre-run seeding dumps (regenerable with
`--dry-run`), a stale working DB, and the original `DATASET-DESIGN.md` proposal —
self-declared historical, and outranked by `docs/TRANSCRIPT-RATIONALE.md` wherever
the two disagree. The bug phase 0 found is fixed and committed (`c966555`).

## Known limitations

Dataset-level, not defects: N=3–5 per cell brackets rates only roughly; longer
transcripts and harder material are backlogged.

**Thinking is untested because production cannot reach it.** Reasoning effort is
pinned off deployment-wide (`llm/base.py` `REASONING_EFFORT_ENABLED`), measured on
MIRA's personas as not improving answer quality, and `AnthropicProvider` has no
thinking translation to switch back on. So this is a property of the deployment, not
a gap in the eval — and `harness/run_extraction.py --thinking {off,low,medium,high}`
can still measure it here, since it calls the SDK directly. See `../OPEN-ITEMS.md` →
"Standing decisions".
