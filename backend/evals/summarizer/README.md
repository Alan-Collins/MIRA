# Summarizer model assessment

A fixed, reusable eval for MIRA's `learning_evidence_extraction` pipeline: six contrived
office-hours transcripts plus two seeded-state overlays, with a citable answer key, so any
model or prompt change can be scored against the same bar.

**Current state:** Sonnet 4.6 on the committed prompt scores **zero violations across all
eight cells**. Haiku 4.5 was dropped for summarization (decision, 2026-07-21) — see
[findings/PROMPTFIX-FINDINGS.md](findings/PROMPTFIX-FINDINGS.md), which carries the final
scoreboard and supersedes the baseline read in `findings/MATRIX-FINDINGS.md`.

## Read this first

| If you want to… | Go to |
|---|---|
| know what was concluded | `findings/PROMPTFIX-FINDINGS.md` (final), then `findings/MATRIX-FINDINGS.md` (baseline) |
| run something new | `harness/` and the recipe below |
| know why an expectation is what it is | `design/TRANSCRIPT-RATIONALE.md` — the living spec, one entry per planted signal |
| read the transcripts as prose | `design/TRANSCRIPTS-FOR-REVIEW.md` |
| understand the S1/S2/S3 seeded cases | `design/SEEDED-STATE-CASES.md` |
| see raw model outputs from a past run | `runs/NN-*/outputs/` |

## Layout

```
harness/      the runnable eval — the only directory you edit to run something new
  fixtures_data.py   single source of truth: transcripts + answer keys
  seeder.py          fixtures_data -> seed/*.sql (also validates the fixture DB)
  run_extraction.py  one extraction call, model + thinking swappable
  run_matrix.py      cells x models x replicates, sequential and resume-safe
  scorer.py          outputs -> RESULTS.md (+ .scores.json)
  paths.py           shared path resolution
  seed/              generated SQL, one file per cell (regenerate, don't edit)
  fixture-db/        frozen DB the eval reads from
design/       dataset spec, methodology, and the review that shaped the answer key
findings/     the two documents worth reading for conclusions
runs/         one directory per experiment, chronological
backlog/      open follow-ups (ITEM-2-PLAN.md is referenced from the repo PROGRESS.md)
archive/      superseded and regenerable material, kept for provenance
```

## Running an experiment

Everything runs from `backend/` so `uv` picks up the right project. Scripts locate the repo
by walking up from their own file, so absolute paths work from anywhere.

```bash
cd backend
H=../.scratch/model_assessments/summarizer/harness

# 1. Regenerate seeds after any fixtures_data.py edit (also runs the fixture-DB checks)
uv run python $H/seeder.py

# 2. Validate seeding without spending anything
uv run python $H/run_extraction.py --dry-run --conv-id eval-a-expert-s1 \
    --seed-sql $H/seed/seed-a-expert-s1.sql --out /tmp/dryrun.json

# 3. Run the matrix -> runs/current/outputs/ (resume-safe: existing outputs are skipped)
uv run python $H/run_matrix.py                          # all 8 cells x both models
uv run python $H/run_matrix.py --cells a-expert,a-novice --models claude-sonnet-4-6

# 4. Score it -> runs/current/RESULTS.md + RESULTS.scores.json
uv run python $H/scorer.py --dir ../.scratch/model_assessments/summarizer/runs/current/outputs --json

# 5. Name the run so the history stays readable
mv ../.scratch/model_assessments/summarizer/runs/{current,05-whatever-changed}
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
| `01-baseline-matrix` | 56 | Haiku 4.5 vs Sonnet 4.6, pre-fix baseline | `findings/MATRIX-FINDINGS.md` |
| `02-promptfix-a-cells` | 20 | Attribution-rules rewrite, A cells both models | `findings/PROMPTFIX-FINDINGS.md` |
| `03-sonnet-final-sweep` | 28 | Sonnet across all 8 cells after the quirk fixes | ” |
| `04-s2fix` | 3 | Incremental no-re-emit fix (commit `af5ddba`) | ” |

## Archive

Kept for provenance; nothing here feeds the current analysis.

- `archive/phase0-single-transcript/` — the original N=1 eval on one real transcript. It
  found the TA-topic scoping bug fixed in `c966555`, and its comparison docs are the only
  record of Sonnet 5 and of thinking-enabled runs. Superseded by the contrived dataset.
- `archive/dryrun-context-dumps/` — pre-run seeding validation dumps, taken 2026-07-21 at
  10:58, one minute *before* `seeder.py` was fixed to write raw UTF-8 (`ensure_ascii=False`).
  Their transcripts therefore carry ASCII backslash-u escapes where the seeds that were
  actually run contain real em-dashes; don't mistake that for drift. (The em-dash matters —
  `findings/MATRIX-FINDINGS.md` reports Sonnet silently mangling it in quoted turns.)
  Regenerable with `--dry-run`.
- `archive/stale-working-files/` — `mira-eval.sqlite` (a stale working copy),
  `scores.json` (byte-identical duplicate of `runs/01-baseline-matrix/RESULTS.scores.json`),
  and a `__pycache__`.
- `archive/DATASET-DESIGN.md` — the original proposal. Self-declared historical; where it
  disagrees with `design/TRANSCRIPT-RATIONALE.md`, the latter wins.

## Known limitations

Dataset-level, not defects: N=3–5 per cell brackets rates only roughly; thinking is
untested (unsupported in MIRA — see `backlog/ITEM-2-PLAN.md`); longer transcripts and
harder material are backlogged.
