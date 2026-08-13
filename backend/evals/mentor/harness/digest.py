#!/usr/bin/env python3
"""Aggregate a model x replicate matrix into one comparison. Free and idempotent.

`scorer.py` answers "what happened in this run". This answers the two questions a
matrix exists for: **does a check fire because of the model, or because of the
prompt**, and **is a difference a vendor difference or a model difference**.

Expects `<root>/<model>/r<N>/<probe>.json`, as written by
`run_matrix.py --replicates`. Judge verdicts are read from each replicate's own
`judge-cache.json`, so a matrix that has not been judged still digests — the
judged columns simply report as pending rather than silently as clean.

The distinction this is built to draw, from `PROMPT_NOTES.md`:

- a check that fires on **every model of every vendor** is a prompt gap — the
  prompt does not actually say the thing;
- a check that fires on **one model** while others are clean is a selection
  signal, and the prompt should be left alone;
- **two models of the same vendor are one data point.** The vendor column exists
  so that cannot be misread, because it has been: two entries sat at
  `reproduced` on Anthropic-only evidence and became `model-specific` the moment
  GPT columns arrived.

    cd backend
    uv run python evals/mentor/harness/digest.py --root evals/mentor/runs/matrix-0.2
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402
import scorer  # noqa: E402

# Which vendor each model id belongs to. A matrix that cannot say this cannot
# tell "reproduced across vendors" from "reproduced within one".
VENDORS = {"gpt": "openai", "claude": "anthropic"}


def vendor_of(model: str) -> str:
    for prefix, vendor in VENDORS.items():
        if model.startswith(prefix):
            return vendor
    return "unknown"


@dataclass
class Cell:
    """One (model, check) pair across replicates."""

    decided: int = 0
    violations: int = 0
    statuses: list[str] = field(default_factory=list)

    @property
    def rate(self) -> float:
        return self.violations / self.decided if self.decided else 0.0

    def render(self) -> str:
        if not self.decided:
            return "  –  "
        return f"{self.violations}/{self.decided}"


UNDECIDED = {"judge_pending", "not_applicable", "judge_error"}


async def collect(root: Path) -> tuple[dict, dict, dict]:
    """Score every output under `root`. Returns (cells, headline, meta)."""
    cells: dict[tuple[str, str, str], Cell] = defaultdict(Cell)
    headline: dict[str, Cell] = defaultdict(Cell)
    meta: dict[str, dict] = {}
    # How many times each (model, probe) was actually run. Standing checks are
    # appended by the scorer only when they FIRE, so counting their appearances
    # gives every one of them a denominator equal to its numerator — `5/5` for a
    # check that fired on 5 of 5 runs and `1/1` for one that fired on 1 of 5,
    # both reading as 100%. The run count is the honest denominator.
    run_counts: dict[tuple[str, str], int] = defaultdict(int)
    standing: set[tuple[str, str, str]] = set()

    for model_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        replicate_dirs = sorted(p for p in model_dir.iterdir() if p.is_dir()) or [
            model_dir
        ]
        for rep_dir in replicate_dirs:
            cache_path = rep_dir / "judge-cache.json"
            cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
            for path in sorted(rep_dir.glob("*.json")):
                if path.name.startswith(("judge-", "RESULTS")):
                    continue
                output = json.loads(path.read_text())
                output["_stem"] = path.stem
                model = output["run"]["model"]
                meta.setdefault(model, {
                    "provider": output["run"]["provider"],
                    "vendor": vendor_of(model),
                    "dataset": output["run"]["dataset_version"],
                    "fixture": output["run"].get("fixture_hash", "?"),
                    "runs": 0,
                })
                meta[model]["runs"] += 1
                run_counts[(model, output["run"]["probe_id"])] += 1

                for verdict in await scorer.score_output(output, cache):
                    if verdict.contested:
                        continue
                    key = (model, verdict.probe_id, verdict.check_id)
                    cell = cells[key]
                    cell.statuses.append(verdict.status)
                    if verdict.check_type in ("standing", "provenance"):
                        standing.add(key)
                    if verdict.status in UNDECIDED:
                        continue
                    cell.decided += 1
                    headline[model].decided += 1
                    if verdict.status == "violation":
                        cell.violations += 1
                        headline[model].violations += 1

    # Give every standing check the denominator it actually had, and record the
    # clean runs the scorer never emitted a verdict for.
    for model, probe_id, check_id in standing:
        cell = cells[(model, probe_id, check_id)]
        total = run_counts[(model, probe_id)]
        headline[model].decided += total - cell.decided
        cell.decided = total
    # A standing check that fired for one model says nothing about the models it
    # never fired for unless they are shown as clean over their own runs.
    for (model, probe_id, check_id) in list(standing):
        for other in list(meta):
            key = (other, probe_id, check_id)
            if key in cells or not run_counts.get((other, probe_id)):
                continue
            cells[key] = Cell(decided=run_counts[(other, probe_id)], violations=0)
            headline[other].decided += run_counts[(other, probe_id)]
    return cells, headline, meta


def classify(row: dict[str, Cell], vendors: dict[str, str]) -> str:
    """What a check's pattern across models means for the prompt."""
    firing = {m for m, c in row.items() if c.violations}
    decided = {m for m, c in row.items() if c.decided}
    if not firing:
        return "clean"
    if firing == decided and len({vendors[m] for m in firing}) > 1:
        return "**PROMPT GAP** (every model, >1 vendor)"
    if len({vendors[m] for m in firing}) > 1:
        return "cross-vendor"
    return f"{list({vendors[m] for m in firing})[0]}-only"


def render(cells: dict, headline: dict, meta: dict) -> str:
    models = sorted(meta, key=lambda m: (meta[m]["vendor"], m))
    vendors = {m: meta[m]["vendor"] for m in models}
    lines = ["# Mentor eval — model matrix", ""]

    lines += ["| model | vendor | runs | decided | violations | rate |",
              "|---|---|---|---|---|---|"]
    for model in models:
        cell = headline[model]
        lines.append(
            f"| `{model}` | {vendors[model]} | {meta[model]['runs']} | "
            f"{cell.decided} | {cell.violations} | {100 * cell.rate:.0f}% |"
        )
    lines += ["", "Rates exclude judge-pending, not-applicable, judge-error and "
                  "contested checks, none of which have decided anything.", ""]

    rows: dict[tuple[str, str], dict[str, Cell]] = defaultdict(dict)
    for (model, probe_id, check_id), cell in cells.items():
        rows[(probe_id, check_id)][model] = cell

    lines += ["## Checks that fired anywhere", "",
              "| probe | check | " + " | ".join(f"`{m}`" for m in models)
              + " | reading |",
              "|---" * (len(models) + 3) + "|"]
    any_fired = False
    for (probe_id, check_id) in sorted(rows):
        row = rows[(probe_id, check_id)]
        if not any(c.violations for c in row.values()):
            continue
        any_fired = True
        cols = " | ".join(row.get(m, Cell()).render() for m in models)
        lines.append(f"| {probe_id} | `{check_id}` | {cols} | "
                     f"{classify(row, vendors)} |")
    if not any_fired:
        lines.append("| — | — |" + " — |" * len(models) + " nothing fired |")

    lines += ["", "## Checks clean on every model", ""]
    clean = [f"{p} `{c}`" for (p, c), row in sorted(rows.items())
             if not any(x.violations for x in row.values())
             and any(x.decided for x in row.values())]
    lines.append(", ".join(clean) if clean else "(none)")

    pending = [f"{p} `{c}`" for (p, c), row in sorted(rows.items())
               if not any(x.decided for x in row.values())]
    if pending:
        lines += ["", "## Never decided anywhere (judge not run, or not applicable)",
                  "", ", ".join(pending)]
    return "\n".join(lines) + "\n"


async def main_async(args: argparse.Namespace) -> int:
    root = Path(args.root)
    if not root.is_dir():
        raise SystemExit(f"no such matrix root: {root}")
    cells, headline, meta = await collect(root)
    if not meta:
        raise SystemExit(f"no probe outputs under {root}")
    report = render(cells, headline, meta)
    (root / "DIGEST.md").write_text(report)
    print(report)
    print(f"written to {root / 'DIGEST.md'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True,
                        help="matrix root holding <model>/r<N>/ directories")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
