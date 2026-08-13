"""Shared path resolution for the summarizer eval harness.

Locations are derived by walking up from this file until the repo root (the
directory containing `backend/`) is found, rather than by counting parent
levels. The old `HERE.parents[1] / "backend"` form silently broke on the first
of this directory's three moves (`.scratch/haiku-summarizer-eval/` ->
`.scratch/model_assessments/summarizer/` -> `backend/evals/summarizer/`); this
form has now survived two more without an edit.
"""

from __future__ import annotations

from pathlib import Path

HARNESS = Path(__file__).resolve().parent
EVAL_ROOT = HARNESS.parent


def _find_repo_root(start: Path) -> Path:
    for candidate in [start, *start.parents]:
        if (candidate / "backend" / "pyproject.toml").is_file():
            return candidate
    raise RuntimeError(
        f"could not locate the MIRA repo root (a directory containing backend/) "
        f"above {start}"
    )


REPO_ROOT = _find_repo_root(HARNESS)
BACKEND = REPO_ROOT / "backend"

SEED_DIR = HARNESS / "seed"
RUNS_DIR = EVAL_ROOT / "runs"

# Frozen snapshot of backend/mira.sqlite, validated against fixtures_data.py at
# the time it was taken. The eval reads from this — never from the live app DB —
# so ordinary course-authoring work cannot drift the answer key or dirty the
# baseline. See README.md ("The fixture DB") to re-snapshot deliberately.
FIXTURE_DB = HARNESS / "fixture-db" / "mira-eval-base.sqlite"

# Throwaway working copy: overwritten from FIXTURE_DB at the start of every run,
# then seeded. Nothing here is worth keeping between runs.
WORK_DB = HARNESS / "mira-eval.sqlite"

# Default landing zone for a new experiment. Rename it to runs/NN-<what-changed>/
# once scored, so the run history stays chronological and self-describing.
CURRENT_RUN = RUNS_DIR / "current"
