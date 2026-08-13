#!/usr/bin/env python3
"""Run probes x models x replicates, resume-safe.

Existing output files are skipped, so a crashed or interrupted run can simply
be re-invoked. Outputs land in runs/current/outputs/ — rename the directory
after the run so history stays readable (summarizer convention).

One `run_probe.py` SUBPROCESS per cell, which is what makes a crashed cell cost
one cell. The cost is that each cell re-imports the MIRA package: measured at
~5s of process startup against ~2.5s of API time, so a sequential N=5 five-model
matrix spends over three of its five hours doing nothing but starting Python.
`--workers` runs those subprocesses concurrently.

**Parallelism cannot change a result here.** Every cell is an independent
one-shot request — no shared state, no cache to warm, one output file per cell
written by its own process. It changes wall time and the odds of a 429, nothing
else. Keep it modest per provider rather than maximal; a rate-limit failure costs
a whole cell, and `run_probe.py` already retries within one.

Usage (from backend/ so uv picks up the project env):
    uv run python ../.scratch/model_assessments/Exercises/harness/run_matrix.py
    uv run python .../run_matrix.py --models claude-haiku-4-5 --replicates 1
    uv run python .../run_matrix.py --probes ST-01,BC-02
    uv run python .../run_matrix.py --replicates 5 --workers 8
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402


def resolve_out_dir(arg: str | None) -> Path:
    """`--out-dir` must be absolute; the default is the only computed path.

    A relative path was previously anchored under `Exercises/` rather than the
    caller's cwd, so a path correct relative to `backend/` landed in
    `.scratch/model_assessments/.scratch/model_assessments/...` — a full N=3 run
    written where no scorer would look, reported as success. Rather than pick a
    base and hope the caller assumed the same one, demand an unambiguous path.
    """
    if arg is None:
        return paths.RUNS / "current" / "outputs"
    out = Path(arg)
    if not out.is_absolute():
        raise SystemExit(
            f"--out-dir must be an absolute path, got {arg!r}. "
            f"Use e.g. {paths.RUNS}/<run-name>/outputs")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", default="claude-haiku-4-5",
                        help="comma-separated model ids")
    parser.add_argument("--replicates", type=int, default=1)
    parser.add_argument("--probes", default=None,
                        help="comma-separated probe ids (default: all)")
    parser.add_argument("--personas", default=None,
                        help="comma-separated personas (e.g. assessor,predict_run)")
    parser.add_argument("--families", default=None,
                        help="comma-separated families (e.g. strictness,openness)")
    parser.add_argument("--provider", default="anthropic",
                        help="'anthropic' (SDK direct) or a mira.llm provider name")
    parser.add_argument("--reasoning-effort", default=None,
                        choices=["minimal", "low", "medium", "high"],
                        help="providers that support it (openai_responses)")
    parser.add_argument("--out-dir", default=None,
                        help="output directory (default: runs/current/outputs)")
    parser.add_argument("--staged", action="store_true",
                        help="also run probes from dataset/probes_staging.py "
                             "(not yet merged into PROBES)")
    parser.add_argument("--workers", type=int, default=1,
                        help="cells run concurrently (default 1). Cells are "
                             "independent one-shot requests, so this changes "
                             "wall time and 429 odds only, never a result.")
    args = parser.parse_args()

    # Must precede `selected = list(d.PROBES)` below, and is forwarded to
    # each run_probe subprocess so the child resolves the same set.
    if args.staged:
        import probes_staging
        probes_staging.splice_into_live()

    selected = list(d.PROBES)
    if args.personas:
        wanted = set(args.personas.split(","))
        selected = [p for p in selected if p["persona"] in wanted]
    if args.families:
        wanted = set(args.families.split(","))
        selected = [p for p in selected if p["family"] in wanted]
    probe_ids = (args.probes.split(",") if args.probes
                 else [p["id"] for p in selected])
    models = args.models.split(",")
    out_dir = resolve_out_dir(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"writing to {out_dir}")

    # Effort is part of the cell identity: the same model at two efforts is two
    # different subjects. Anthropic-without-effort keeps the historical filename
    # so existing runs still resume.
    suffix = "" if args.reasoning_effort is None else f"-{args.reasoning_effort}"

    total = len(probe_ids) * len(models) * args.replicates
    skipped = 0
    cells = []
    for model in models:
        for probe_id in probe_ids:
            for rep in range(1, args.replicates + 1):
                out = out_dir / f"{probe_id}-{model}{suffix}-r{rep}.json"
                if out.exists():
                    skipped += 1
                    continue
                cells.append((probe_id, model, rep, out))

    workers = max(1, args.workers)
    print(f"{len(cells)} cells to run ({skipped} already on disk), "
          f"{workers} worker(s)")
    counter = {"done": 0, "failed": 0}
    lock = threading.Lock()
    started = time.perf_counter()

    def run_cell(cell):
        probe_id, model, rep, out = cell
        cmd = [sys.executable, str(paths.HERE / "run_probe.py"),
               "--probe", probe_id, "--model", model,
               "--replicate", str(rep), "--out", str(out),
               "--provider", args.provider]
        if args.staged:
            cmd.append("--staged")
        if args.reasoning_effort:
            cmd += ["--reasoning-effort", args.reasoning_effort]
        # Child stdout is captured rather than inherited: interleaved lines from
        # N workers are unreadable, and a failure's stderr is the only thing
        # that explains it. Printed under the lock, one cell at a time.
        proc = subprocess.run(cmd, capture_output=True, text=True)
        with lock:
            if proc.returncode == 0:
                counter["done"] += 1
            else:
                counter["failed"] += 1
                print(f"FAILED: {probe_id} {model} r{rep}\n"
                      f"{(proc.stderr or proc.stdout or '').strip()[-500:]}",
                      file=sys.stderr, flush=True)
            n = counter["done"] + counter["failed"]
            if n % 25 == 0 or n == len(cells):
                elapsed = time.perf_counter() - started
                rate = n / elapsed if elapsed else 0
                print(f"  … {n}/{len(cells)} ({elapsed:.0f}s, "
                      f"~{(len(cells) - n) / rate:.0f}s left, "
                      f"{counter['failed']} failed)", flush=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(run_cell, cells))

    print(f"matrix complete: {counter['done']} run, {skipped} skipped (existing), "
          f"{counter['failed']} failed, of {total} cells -> {out_dir}")
    return 1 if counter["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
