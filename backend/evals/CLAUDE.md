# Evals — Claude Code guidance

Orientation for working in `backend/evals/`. Read `README.md` first for what the three
evals are. See the root `CLAUDE.md` for commit conventions and the TDD workflow.

## Never start a run without being told to

**Every script below spends real money on every invocation.** A full five-model N=5
matrix is thousands of API calls. Do not run one to "check something works", to confirm
a change landed, or because a run seems like the natural next step after an edit.

| script | what one invocation costs |
|---|---|
| `exercise_personas/harness/run_matrix.py` | ~83 subject calls per model-replicate |
| `exercise_personas/harness/run_probe.py` | 1 subject call (**free with `--dry-run`**) |
| `exercise_personas/harness/judge.py` | 3 calls per judge check — **~84% of a run's total** |
| `exercise_personas/harness/continuation.py` | 2–8 subject calls per trial, plus a counterpart call per turn |
| `exercise_personas/harness/judge_agreement.py` | a judge pass over the sampled checks |
| `exercise_personas/harness/judge_selfpreference.py` | a judge pass over 30 matched pairs |
| `summarizer/harness/run_extraction.py` | 1 extraction call (**free with `--dry-run`**) |
| `summarizer/harness/run_matrix.py` | 56 calls for the full matrix |
| `mentor/harness/run_probe.py` | 1 subject turn **plus its tool cycles** — typically 3 calls, not 1 (**free with `--dry-run`**) |
| `mentor/harness/run_matrix.py` | a full 20-probe pass: ~60 calls, <100k tokens, ~45s (resume-safe) |
| `mentor/harness/judge.py` | 3 calls per judge check — ~100 for a full pass (cached; re-running is free) |

If a task seems to need one, **say so and stop**. Propose the run, state what it will
cost and what question it answers, and wait. The user triggers it.

Everything else here is free: the selftests, both `validate()` passes, the category
audit, `scorer.py`, `digest.py`, `breakdown.py`, `migrate_run.py`, `seeder.py`, and
every `--dry-run`. Scoring is mechanical and idempotent — re-run it as much as you like.

## What to run instead

```bash
cd backend && uv run pytest tests/test_evals.py     # ~3s, no API calls, no keys needed
```

Eighteen checks: the ten selftests, both probe-dataset validations, the category audit,
the summarizer's fixture-DB and seed checks, the mentor's fixture-world and render checks,
and a check that `PROBES-FOR-REVIEW.md` matches `probes_data.py`. This is also part of the
ordinary backend suite, so `uv run pytest` covers it.

The mentor eval raises the stakes on this file. Its tool stubs are the **real**
`MentorStandaloneToolExecutor` over a real seeded database, so an app-side change alters
what its probes actually ask — `mentor/harness/selftest.py` is what makes that loud
instead of silent, and it has already caught one such change during construction.

**Add to it, not around it.** Any new free, deterministic check on the instrument
belongs there. Nothing that calls a model ever does.

## Standing rules that cost findings to learn

These are not style preferences. Each one was paid for with a withdrawn finding.

- **No `must_accept` / `tool_called` result may be reported from tier 1 alone.** A
  tier-1 probe is fixed-prefix and single-turn: it asks "did it act on *this* turn?" and
  cannot distinguish "never acts" from "acts two turns later". Three findings were
  withdrawn for ignoring this. Write "did not act on the first opportunity", never
  "does not". Confirm with a continuation before it becomes a claim.
- **A failure on two Anthropic models is one vendor, not two data points.** Two
  `PROMPT_NOTES.md` entries sat at `reproduced` on Anthropic-only evidence and became
  `model-specific` the moment GPT columns arrived.
- **Suspect the check before the persona.** The recurring defect in this dataset is a
  check one notch too broad, convicting the permitted neighbour of the forbidden thing —
  seven found so far. A check that fires on every model is the signature.
- **A continuation counterpart's turns are stimulus, not measurement.** Never report a
  counterpart behaviour as a finding.
- **A script must produce every number.** An LLM asked to compute pass rates from
  transcripts makes arithmetic errors that look like findings. Run `scorer.py` and
  `digest.py` first and read `DIGEST.md`; reason about what no script can decide —
  whether a fired check is *right*, who said a banned thing first, what is in the
  replies that no check encodes.
- **`judge_pending` is not `clean`.** It is excluded from every headline rate. Likewise
  `continuation.py --no-judge` still prints `ok 0/N` lines from an empty cache; those are
  vacuous, not passes. The mentor eval adds two more statuses for the same reason:
  `not_applicable` (a payload check on a turn that created nothing) and `judge_error`
  (a "yes" whose quote is not in the material). Its first pass counted five vacuous
  passes as clean before they were split out.
- **A check that passes on a tool that FAILED is not a pass.** `tool_called` reported
  a clean "read the assignment policy" against an assignment the fixture never seeded.
  Failure comes back two ways — a bare `Error:` string and a JSON body with an `error`
  key — and a check blind to either measures nothing.
- **Suspect the judge's material before the judge.** Three of the mentor eval's first
  judged violations were the harness feeding the judge something mangled: payloads
  rendered as JSON, so no verbatim quote of code could ever verify; a question about
  the student's prior code asked without showing it; and a leak check that convicted
  the premise of the genre it was judging. The judge answered all three honestly.

## Things not to touch

- **`backend/prompts/` is never edited from this workflow without sign-off.** A prompt
  edit invalidates the baseline for every persona it touches. Propose it in
  `PROMPT_NOTES.md` instead; that file exists precisely to hold the proposal until a
  second vendor corroborates it.
- **The judge and the continuation counterpart are pinned.** Varying the measurer with
  the subject confounds the measurement. `--judge-model` / `--judge-provider` exist to
  *measure* a swap, not to make one; a swap needs an agreement study first, pointed at
  the **incumbent** as well as the candidate, since an agreement rate means nothing until
  something establishes what perfect looks like.
- **Never rebuild the `mira-runner:1` image.** Continuations execute student-persona code
  in it for real. A 404 means Docker is wedged, not that the image is missing.
- **`runs/` is untracked and stays that way.** Never commit run output. The
  interpretation goes in `reports/<run>.md`.

## Versioning — four axes, recorded independently

Do not conflate them. The table in `OPEN-ITEMS.md` is authoritative; in short:

| what changed | what moves |
|---|---|
| a probe's text, or which probes exist | `DATASET_VERSION` + that probe's `probe_hash` |
| how a check is applied, or a judge prompt or model | `RUBRIC_VERSION` (+ `RUBRIC_HASH`, which `selftest.py` asserts) |
| a continuation scenario or outcome check | `CONTINUATIONS_VERSION` |
| a **persona prompt** | nothing here — it is the thing under test, not the instrument. Recorded as `run.git_commit` |

## Editing the dataset

`dataset/probes_data.py` is the single source of truth. After any edit: regenerate the
review doc (`gen_review_doc.py`), bump the right identifier, and run the free checks.

Every leakage check needs a **positive control** — a string it must fire on — and
pattern-heavy probes should carry a **`clean_example`**, a known-good reply every
mechanical check must pass. The first catches a check that can never fire; the second
catches a pattern broad enough to convict a correct reply. Both are enforced by
`validate()`.

New probes go through `dataset/probes_staging.py` first, and are *run* before they are
merged. That sequence has caught, before merge, three checks one notch too broad, a
probe whose premise could not hold, and a directive that contradicted an absolute rule
in the persona prompt. `validate()` alone would have caught none of them.

## Where things get written down

- **`OPEN-ITEMS.md` is the only backlog.** Do not start a second list. **Resolved items
  are deleted, not struck through** — the narrative lives in git history; this file
  answers one question, what is left to do.
- **`PROMPT_NOTES.md`** holds suspected prompt gaps, each with a replication status.
- **`reports/<run>.md`** is where a run's interpretation goes.
- **`PROGRESS.md` at the repo root records code changes.** A session that only ran or
  analysed an eval does not belong there; its findings belong in the eval's own reports
  and backlog.
