#!/usr/bin/env python3
"""Run the eval matrix: cells × models × replicates, sequentially, resume-safe.

Each run shells out to run_extraction.py with the cell's seed file, thinking off
(production parity). Outputs land in outputs/{cell}__{model}__r{N}.json; existing
outputs are skipped, so the script can be re-run after an interruption.

Run from anywhere: uv run python run_matrix.py   (uses backend's uv project)
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import fixtures_data as F
import paths

HERE = paths.HARNESS
BACKEND = paths.BACKEND


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--cells", default=None,
        help="comma-separated cell subset (default: all cells)",
    )
    parser.add_argument(
        "--out-dir", type=Path, default=paths.CURRENT_RUN / "outputs",
        help="output directory. Defaults to runs/current/outputs; rename runs/current "
        "to runs/NN-<what-changed> once scored, so run history stays chronological.",
    )
    parser.add_argument(
        "--models", default=None,
        help="comma-separated model subset (default: all of fixtures_data.MODELS)",
    )
    args = parser.parse_args()

    cells = list(F.CELLS) if args.cells is None else args.cells.split(",")
    unknown = [c for c in cells if c not in F.CELLS]
    if unknown:
        raise SystemExit(f"unknown cells: {unknown}")
    models = F.MODELS if args.models is None else args.models.split(",")
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs: list[tuple[str, str, int]] = []
    for cell in cells:
        for model in models:
            for rep in range(1, F.CELLS[cell]["replicates"] + 1):
                jobs.append((cell, model, rep))

    done = skipped = failed = 0
    started = time.time()
    for i, (cell, model, rep) in enumerate(jobs, 1):
        out = out_dir / f"{cell}__{model}__r{rep}.json"
        if out.exists():
            skipped += 1
            continue
        cmd = [
            "uv", "run", "python", str(HERE / "run_extraction.py"),
            "--model", model,
            "--thinking", "off",
            "--conv-id", F.conv_id(cell),
            "--seed-sql", str(paths.SEED_DIR / f"seed-{cell}.sql"),
            "--db", str(paths.WORK_DB),
            "--out", str(out),
        ]
        print(f"[{i}/{len(jobs)}] {cell} {model} r{rep} ...", flush=True)
        try:
            proc = subprocess.run(
                cmd, cwd=BACKEND, capture_output=True, text=True, timeout=600
            )
        except subprocess.TimeoutExpired:
            print(f"  TIMEOUT: {cell} {model} r{rep}", flush=True)
            failed += 1
            continue
        if proc.returncode != 0:
            failed += 1
            print(f"  FAILED (rc={proc.returncode}): {proc.stderr.strip()[-500:]}", flush=True)
            # A validation failure (e.g. unknown ta_topic uid) is itself a scoreable
            # defect — record it so the scorer can count it instead of losing the run.
            out.with_suffix(".failed.txt").write_text(
                f"cmd: {' '.join(cmd)}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
            )
        else:
            done += 1
            print(f"  ok: {proc.stdout.strip().splitlines()[-1]}", flush=True)
    print(
        f"\nmatrix complete in {time.time() - started:.0f}s: "
        f"{done} ran, {skipped} skipped (existing), {failed} failed"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
