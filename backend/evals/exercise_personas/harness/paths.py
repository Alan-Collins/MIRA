"""Shared path resolution for the exercise-persona eval harness.

Scripts locate the repo by walking up from this file, so absolute paths work
from anywhere (same pattern as the summarizer harness).
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # .../Exercises/harness
EXERCISES = HERE.parent                          # .../Exercises
DATASET = EXERCISES / "dataset"
RUNS = EXERCISES / "runs"

_p = HERE
while _p != _p.parent:
    if (_p / "backend" / "src" / "mira").is_dir():
        REPO = _p
        break
    _p = _p.parent
else:  # pragma: no cover
    raise RuntimeError("could not locate the MIRA repo root above " + str(HERE))

BACKEND = REPO / "backend"
PROMPTS_DIR = BACKEND / "prompts"


def setup_sys_path() -> None:
    """Make `mira.*` and `probes_data` importable."""
    for p in (str(BACKEND / "src"), str(DATASET)):
        if p not in sys.path:
            sys.path.insert(0, p)
