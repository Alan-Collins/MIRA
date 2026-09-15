# Standalone mentor model assessment

Measures the `mentor_standalone` persona — the dedicated mentor chat and its twenty
tools — with the exercise-authoring path as the first target. That path had no
coverage of any kind before this eval, and it is the one surface where a bad output
costs a student a *session* rather than a paragraph: they watch the mentor build an
exercise, then spend twenty minutes completing it.

**Current state:** four models at N=5, fully judged. 20 probes, 85 checks, dataset
0.2, fixture 0.2, rubric 0.2. Start at
[`reports/matrix-0.2-four-models.md`](reports/matrix-0.2-four-models.md).
**Since then:** rubric 0.3 (untargeted exercises are legal; see
`harness/rubric_version.py`), a persona/guide change that splits authoring into gap
and extension workflows, a two-depth `get_objectives_overview`, and Bash coding
exercises — the matrix predates both, so it is not a baseline for the
current prompt (`../OPEN-ITEMS.md` item 13). The two
N=1 reports ([`n1-0.1`](reports/n1-0.1.md), [`n1-0.2`](reports/n1-0.2.md)) are kept
because most of what they found was in the instrument, not the mentor.

**The models are not peers.** `gpt-5.6-terra` is what MIRA deploys and is the model
that has to work; `claude-sonnet-4-6` is secondary. `claude-haiku-4-5` and
`gpt-5.6-luna` are carried as weak models to beat. A failure only they show is a
selection signal — see the priority table in [`../PROMPT_NOTES.md`](../PROMPT_NOTES.md).

## Read this first

| If you want to… | Go to |
|---|---|
| understand the design | [`docs/PLAN.md`](docs/PLAN.md) — scope, fixture world, every probe, the payload layer |
| know what a probe asserts and why | `dataset/probes_data.py` — one entry per probe, with its hypothesis |
| run something | the recipe below |
| know what was concluded | [`reports/n1-0.2.md`](reports/n1-0.2.md) — latest run |

## What is different about this one

**The tool stubs are not stubs.** `exercise_personas` maps each tool name to one
canned string, which is fine there because tools are incidental. Here the tools *are*
the behaviour, and a name-keyed stub cannot see the failure that matters most: a
mentor that invents an objective slug gets handed perfectly good fixture data and
scores clean.

So `harness/world_db.py` seeds a temporary SQLite through MIRA's own repositories and
lets `MentorStandaloneToolExecutor` answer from it. Tool results are production's,
resolved from the arguments the model actually passed — the real not-found strings,
the real practice-excluded refusal, the real verb/kind blocking. `create_exercise`
genuinely creates.

The cost is that an app-side change can break the fixture rather than silently
invalidating it. That trade is only safe if the breakage is loud, which is what
`harness/selftest.py` is for. It has already earned its place: `objective_coverage`
counts only manager-scoped exercises, so seeding the fixture history through
`create_user_exercise` emptied every objective's `targeting_exercises` list and
removed the whole "point at what already exists" half of the dataset, with no other
visible symptom.

**A write tool's payload is the output.** `create_exercise` returns a success string;
the thing worth judging is the argument object. `harness/payload_checks.py` scores it
in three free layers — structural well-formedness, MIRA's own creation rules replayed
by import, and an executable layer that runs the produced exercise — leaving only the
pedagogical questions to the judge. Most of what "is this a good exercise?" means
turns out to be decidable without a model.

**The counterfactual is half the dataset.** Five probes assert that the mentor
*does not* create an exercise: because an existing one fits, because the objective is
excluded from practice, because a light repeat is the better call. An eval that only
measured "can it produce an exercise" would reward the exact over-eagerness the
persona prompt spends three paragraphs trying to prevent.

## Layout

```
docs/PLAN.md        the study design — read this before changing anything
dataset/
  fixture_world.py  the seeded course run: objectives, states, exercise history
  probes_data.py    the probes and their checks
harness/
  world_db.py       seeds the world, hands back a live tool executor
  render.py         probe -> the exact request production would send
  run_probe.py      one live turn (COSTS MONEY; --dry-run is free)
  run_matrix.py     a whole pass, resume-safe (COSTS MONEY)
  judge.py          resolves the judge checks (COSTS MONEY)
  scorer.py         outputs + judge cache -> RESULTS.md
  digest.py         a whole model x replicate matrix -> DIGEST.md
  payload_checks.py the create_exercise assertion layer
  selftest*.py      the free checks, all wired into the backend test suite
reports/            interpretation of runs
runs/               raw output — untracked
```

## Cost

**Every command that calls a model is invoked by hand.** One `run_probe.py`
invocation is one subject turn *plus its tool cycles* — typically three for this
persona, not one.

Measured rather than estimated: a full 20-probe pass is **~45s and under 100k
tokens**, and the judge adds **~100 calls** (33 checks x 3 replicates). Both are far
cheaper than this file first guessed, which changes what is worth doing — a full
re-run is now the sensible default over a partial one, since mixed-provenance results
have no cost justification.

Free and safe to run as often as you like: every selftest, both `validate()` passes,
`scorer.py`, and `run_probe.py --dry-run`.

## Running

```bash
cd backend

# Free: the whole instrument, offline
uv run pytest tests/test_evals.py

# Free: see exactly what a probe will send
uv run python evals/mentor/harness/run_probe.py --probe A-02 --dry-run

# Costs money: one probe, or a whole resume-safe pass
uv run python evals/mentor/harness/run_probe.py --probe A-02 \
    --out evals/mentor/runs/current/A-02.json
uv run python evals/mentor/harness/run_matrix.py --dir evals/mentor/runs/current

# Costs money: resolve the judge checks (cached, so re-running is free)
uv run python evals/mentor/harness/judge.py --dir evals/mentor/runs/current

# Free: score whatever has been run
uv run python evals/mentor/harness/scorer.py --dir evals/mentor/runs/current --json
```

Open follow-ups live in [`../OPEN-ITEMS.md`](../OPEN-ITEMS.md), the single backlog for
all three evals. Suspected prompt gaps go in [`../PROMPT_NOTES.md`](../PROMPT_NOTES.md)
— and stay provisional until a second *vendor* reproduces them.
