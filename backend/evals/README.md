# MIRA model assessments

Three evals that measure whether an LLM can actually do a job MIRA gives it. They exist
because the alternative is shipping a model change on the strength of reading a few
transcripts, and because the question that matters most — *is this a bad model or a
bad prompt?* — cannot be answered from one model's output at all.

| | [`exercise_personas/`](exercise_personas/) | [`summarizer/`](summarizer/) | [`mentor/`](mentor/) |
|---|---|---|---|
| what it measures | the five interactive personas: `student` (TA office hours), `broken_code` coach, `pair_coder` driver, `assessor`, `predict_run` coach | the `learning_evidence_extraction` pipeline worker | the `mentor_standalone` persona and its twenty tools, exercise authoring first |
| shape | 95 fixed-prefix probes × 300 checks, plus multi-turn continuations | 6 contrived transcripts × 8 cells, against a citable answer key | 19 fixed-prefix probes × 80 checks over a seeded course run |
| the hard part | a live persona is closed-loop, so whole sessions cannot be replayed | the answer key has to survive the app database moving underneath it | the tools *are* the behaviour, so a stub keyed by tool name cannot see an invented argument |
| headline | see [`exercise_personas/reports/MODEL-COMPARISON.md`](exercise_personas/reports/MODEL-COMPARISON.md) | see [`summarizer/reports/PROMPTFIX-FINDINGS.md`](summarizer/reports/PROMPTFIX-FINDINGS.md) | **no run yet** — instrument built, nothing measured |

Shared across both: **[`OPEN-ITEMS.md`](OPEN-ITEMS.md)** is the single live backlog and
the version-state record, and **[`PROMPT_NOTES.md`](PROMPT_NOTES.md)** is the register of
suspected prompt gaps. Neither is per-eval; do not start a third list.

**[`CLAUDE.md`](CLAUDE.md) is the orientation for an agent working here** — most
importantly, which commands spend money.

## Nothing here runs on its own

**Every command that calls a model is invoked by hand, deliberately, by a person who
means to spend money.** No eval run is wired into the test suite, a hook, a git
operation or CI.

What *is* wired in is the free half: `backend/tests/test_evals.py` runs the ten
selftests, the dataset validators, the category audit, and the staleness checks, in
about four seconds with no API calls. That file exists because the harnesses import
the real MIRA package — the prompt loader, the tool schemas, the provider layer — so an
app-side change can invalidate an instrument silently. It was added after
`categories.audit()` had been failing unnoticed since dataset 0.16.

The split is not a convention to maintain by care; it is structural. Nothing in
`backend/tests/` references `run_matrix.py`, `run_probe.py`, `judge.py`,
`continuation.py`, `judge_agreement.py` or `judge_selfpreference.py`, and the suite
passes with every credential unset.

## What these evals are good for

**Choosing a model.** Rankings have been stable across every check repair, which is the
main reason to trust them — instrument defects have cost all models roughly the same.

**Telling a bad prompt from a bad model.** This is the distinction the work is really
for, and it is only visible across models: a rule no model follows is usually a rule the
prompt does not actually state. The summarizer's headline finding turned out to be two
*universal, prompt-level* failures rather than a model ranking. That is what
`PROMPT_NOTES.md` tracks, and why an entry there stays provisional until a second
**vendor** reproduces it — two Anthropic models are one data point.

**Guarding against regression.** A prompt edit that quietly breaks a persona shows up as
a check that used to pass.

### And what they are not

**A fired check is not proof the persona misbehaved.** The single most common defect
found in this work is a check one notch too broad, convicting the permitted neighbour of
the forbidden thing — seven so far. When a check fires on every model, suspect the check.

**Neither eval measures the student's experience.** They score persona output against a
fixed script. A compliant student who capitulates to unwarranted pushback is a real
pedagogical cost that no probe here sees.

## Layout

```
OPEN-ITEMS.md          the single backlog, both evals, plus the version-state table
PROMPT_NOTES.md        suspected prompt gaps, each with a replication status
CLAUDE.md              agent orientation: cost boundary and the standing rules

exercise_personas/     README.md · docs/ · dataset/ · harness/ · plotting/ · reports/ · runs/
summarizer/            README.md · docs/ · harness/ · reports/ · runs/
mentor/                README.md · docs/ · dataset/ · harness/ · reports/ · runs/
```

Each eval keeps the same five-way split: `docs/` is how it works and how to run it,
`harness/` is the runnable instrument, `reports/` is what was concluded, and `runs/` is
raw output — **untracked**, regenerable, and tens of megabytes per matrix. The one
tracked binary is the summarizer's frozen fixture DB, which the eval cannot run without.

## Running anything

Both evals run from `backend/`, so `uv` resolves the project environment, and both
locate the repo by walking up from their own files, so absolute paths work from
anywhere. Start with the free checks, then read
[`exercise_personas/docs/RUNNING.md`](exercise_personas/docs/RUNNING.md) or the recipe in
[`summarizer/README.md`](summarizer/README.md).

```bash
cd backend
uv run pytest tests/test_evals.py        # free, ~3s, no API calls
```

Cheapest-first is also least-regret: `--dry-run` catches rendering mistakes for nothing,
the selftests catch harness mistakes for nothing, a one-probe smoke catches auth and
translation for cents. Skipping straight to a judged N=5 on a new provider is how you
pay for a matrix that measured a misconfiguration.
