"""Shared path resolution for the standalone-mentor eval harness.

Scripts locate the repo by walking up from this file, so absolute paths work
from anywhere (same pattern as the other two harnesses).
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # .../mentor/harness
EVAL_ROOT = HERE.parent                         # .../mentor
DATASET = EVAL_ROOT / "dataset"
RUNS = EVAL_ROOT / "runs"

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
    """Make `mira.*` and the dataset modules importable."""
    for p in (str(BACKEND / "src"), str(DATASET)):
        if p not in sys.path:
            sys.path.insert(0, p)
