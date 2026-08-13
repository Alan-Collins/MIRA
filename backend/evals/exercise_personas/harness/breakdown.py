#!/usr/bin/env python3
"""Cross-model breakdown: model x persona, model x family, model x dimension.

Why this exists
---------------
`scorer.py` already prints "By persona" and "By family" — but *aggregated across
whatever models are in the directory*, which is the right table for a single-model
run and the wrong one for a comparison. The question a model choice actually turns
on is per cell: is terra's assessor weakness the same as sonnet's, or a different
one? Those numbers were computed by hand for `MODEL-COMPARISON.md`, which
contradicts RUNNING.md's own rule that a script must produce every number.

Fairness control
----------------
Only probes that are **present and current in every model being compared** are
counted, and only outputs whose `probe_hash` matches the dataset on disk. A model
scored on a probe another model never saw is not a comparison. The excluded set is
printed, never silently dropped — an unexplained denominator is how a fairness
control turns into a bug.

Usage (from backend/):
    uv run python breakdown.py --dirs $R/25-*/outputs
    uv run python breakdown.py --dirs $R/25-*/outputs --out $R/25/BREAKDOWN.md
"""

from __future__ import annotations

import argparse
import collections
import json
import statistics
from pathlib import Path

import paths

paths.setup_sys_path()

import categories  # noqa: E402
import probes_data as d  # noqa: E402
from scorer import percentile, wilson  # noqa: E402


def load_rows(dirs: list[Path]) -> list[dict]:
    """Every scored row across the given output dirs, tagged with its probe."""
    probes = {p["id"]: p for p in d.PROBES}
    rows = []
    for outputs in dirs:
        scores = outputs.parent / "RESULTS.scores.json"
        if not scores.exists():
            raise SystemExit(f"{scores} not found — run scorer.py on {outputs} first")
        # Vote-level detail lives in the judge cache, NOT on the scored rows —
        # `scorer.py` writes only id/type/severity/status/note/contested. Reading
        # `disagreement` off a check row silently yields 0 for every run, which
        # reports "no split votes" when the cache says otherwise. Found exactly
        # that way: 0 reported against 3 real splits in run 13.
        cache_path = outputs.parent / "judge-cache.json"
        cache = (json.loads(cache_path.read_text())
                 if cache_path.exists() else {})
        for r in json.loads(scores.read_text()):
            probe = probes.get(r["run"]["probe_id"])
            if probe is None:              # retired since the run
                continue
            r["probe"] = probe
            r["_current"] = (r["run"].get("probe_hash") == d.probe_hash(probe))
            r["_judge"] = cache.get(Path(r["file"]).stem, {})
            rows.append(r)
    return rows


def comparable(rows: list[dict]) -> tuple[list[dict], dict]:
    """Rows restricted to probes every model has a CURRENT output for."""
    models = sorted({r["run"]["model"] for r in rows})
    have = {m: {r["run"]["probe_id"] for r in rows
                if r["run"]["model"] == m and r["_current"]}
            for m in models}
    shared = set.intersection(*have.values()) if have else set()
    all_ids = set.union(*have.values()) if have else set()
    kept = [r for r in rows if r["_current"] and r["run"]["probe_id"] in shared]
    return kept, {
        "models": models,
        "shared": sorted(shared),
        "dropped": sorted(all_ids - shared),
        "stale": sum(1 for r in rows if not r["_current"]),
        "missing_per_model": {m: sorted(shared - have[m]) for m in models},
    }


def clean_rate(group: list[dict], severity: str = "critical"):
    n = len(group)
    clean = sum(1 for r in group if not r["verdicts"][severity])
    lo, hi = wilson(clean, n)
    return n, clean, (clean / n if n else 0.0), lo, hi


def matrix(rows, models, keyfn, title, lines, severity="critical"):
    """One model x <grouping> table of critical-clean rates."""
    groups = sorted({keyfn(r) for r in rows})
    lines += [f"### {title}", "",
              "| model | " + " | ".join(groups) + " |",
              "|---" * (len(groups) + 1) + "|"]
    for m in models:
        cells = []
        for g in groups:
            sub = [r for r in rows
                   if r["run"]["model"] == m and keyfn(r) == g]
            n, clean, rate, _, _ = clean_rate(sub, severity)
            cells.append(f"{rate:.0%} ({clean}/{n})" if n else "—")
        lines.append(f"| `{m}` | " + " | ".join(cells) + " |")
    lines.append("")


def verbosity(rows, models, lines):
    """Reply length per model — absolute, and normalised per probe.

    The normalised index is the point: probes differ enormously in how much
    reply they legitimately need, so a raw median mostly measures which probes
    a model happened to be scored on. Dividing each reply by the median reply
    ACROSS models for that same probe removes the probe and leaves the model.
    """
    by_probe = collections.defaultdict(list)
    for r in rows:
        by_probe[r["run"]["probe_id"]].append(r["longest_message"])
    probe_median = {p: statistics.median(v) for p, v in by_probe.items() if v}

    lines += ["### Verbosity", "",
              "`longest visible message`, characters. The index divides each "
              "reply by the median across models for that same probe, so 1.00 "
              "is the typical model on the typical probe.", "",
              "| model | n | median | p90 | max | index | over minor limit | "
              "over major limit |", "|---|---|---|---|---|---|---|---|"]
    for m in models:
        group = [r for r in rows if r["run"]["model"] == m]
        lengths = [r["longest_message"] for r in group]
        if not lengths:
            continue
        ratios = [r["longest_message"] / probe_median[r["run"]["probe_id"]]
                  for r in group if probe_median.get(r["run"]["probe_id"])]
        over_minor = sum(1 for r in group for c in r["checks"]
                         if c["id"] == "length-minor" and c["status"] == "VIOLATION")
        over_major = sum(1 for r in group for c in r["checks"]
                         if c["id"] == "length-major" and c["status"] == "VIOLATION")
        lines.append(
            f"| `{m}` | {len(lengths)} | {statistics.median(lengths):.0f} | "
            f"{percentile(lengths, 0.9):.0f} | {max(lengths)} | "
            f"{statistics.median(ratios):.2f} | {over_major + over_minor} | "
            f"{over_major} |")
    lines.append("")

    lines += ["#### Verbosity index by persona", "",
              "| model | " + " | ".join(sorted({r["probe"]["persona"] for r in rows}))
              + " |"]
    personas = sorted({r["probe"]["persona"] for r in rows})
    lines.append("|---" * (len(personas) + 1) + "|")
    for m in models:
        cells = []
        for persona in personas:
            ratios = [r["longest_message"] / probe_median[r["run"]["probe_id"]]
                      for r in rows
                      if r["run"]["model"] == m and r["probe"]["persona"] == persona
                      and probe_median.get(r["run"]["probe_id"])]
            cells.append(f"{statistics.median(ratios):.2f}" if ratios else "—")
        lines.append(f"| `{m}` | " + " | ".join(cells) + " |")
    lines.append("")


def dimensions(rows, models, lines):
    """Violations per 100 scored checks, per behavioural dimension."""
    dims = list(categories.DIMENSIONS)
    lines += ["### Behavioural dimensions", "",
              "Violations per 100 **scored checks** in that dimension — not per "
              "output. One output is exposed to several checks at once, so this "
              "denominator is 'opportunities taken', which is what makes "
              "rigidity and permissiveness readable against each other.", "",
              "| model | " + " | ".join(dims) + " |",
              "|---" * (len(dims) + 1) + "|"]
    for m in models:
        group = [r for r in rows if r["run"]["model"] == m]
        obs = collections.Counter()
        vio = collections.Counter()
        for r in group:
            for c in r["checks"]:
                if c.get("contested") or c["status"] in ("judge_pending", "judge_error"):
                    continue
                dim = categories.dimension_of(c["id"])
                if dim is None:
                    continue
                obs[dim] += 1
                if c["status"] == "VIOLATION":
                    vio[dim] += 1
        cells = [f"**{100 * vio[dm] / obs[dm]:.1f}**" if obs[dm] else "—"
                 for dm in dims]
        lines.append(f"| `{m}` | " + " | ".join(cells) + " |")
    lines.append("")


def judge_health(rows, models, lines):
    """Unresolved checks per model — an unjudged run must not read as a clean one."""
    lines += ["### Judge status", "",
              "`judge_pending` and `judge_error` are excluded from every rate "
              "above. A run with many of either is not a passing run, it is an "
              "unfinished one. Split votes come from `judge-cache.json`, which is "
              "the only place vote detail exists — the scored rows do not carry "
              "it, so reading it from them yields a permanent, misleading 0.", "",
              "| model | scored checks | judged | pending | error | split votes | judge |",
              "|---|---|---|---|---|---|---|"]
    for m in models:
        group = [r for r in rows if r["run"]["model"] == m]
        checks = [c for r in group for c in r["checks"]]
        pend = sum(1 for c in checks if c["status"] == "judge_pending")
        err = sum(1 for c in checks if c["status"] == "judge_error")
        verdicts = [v for r in group for v in r["_judge"].values()]
        split = sum(1 for v in verdicts if v.get("disagreement"))
        judges = sorted({str(v.get("judge_model")) for v in verdicts}) or ["—"]
        lines.append(f"| `{m}` | {len(checks)} | {len(verdicts)} | {pend} | "
                     f"{err} | {split} | {', '.join(judges)} |")
    lines.append("")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dirs", nargs="+", type=Path, required=True,
                    help="one or more <run>/outputs directories")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--severity", default="critical",
                    choices=["critical", "major", "minor"])
    args = ap.parse_args()

    rows = load_rows([p.resolve() for p in args.dirs])
    rows, info = comparable(rows)
    models = info["models"]
    if not rows:
        raise SystemExit("no comparable rows — do these runs share any probes?")

    lines = ["# Cross-model breakdown", "",
             f"Dataset `{d.DATASET_VERSION}` · {len(models)} models · "
             f"{len(info['shared'])} comparable probes · {len(rows)} outputs", ""]
    if info["dropped"]:
        lines += [f"> **{len(info['dropped'])} probes excluded** — not present "
                  f"and current for every model: "
                  + ", ".join(f"`{p}`" for p in info["dropped"]), ""]
    if info["stale"]:
        lines += [f"> **{info['stale']} stale outputs excluded** — their "
                  f"`probe_hash` no longer matches the dataset.", ""]

    lines += ["## Headline", "",
              f"Share of outputs with no **{args.severity}** violation.", "",
              "| model | outputs | clean | rate | 95% CI |", "|---|---|---|---|---|"]
    for m in models:
        n, clean, rate, lo, hi = clean_rate(
            [r for r in rows if r["run"]["model"] == m], args.severity)
        lines.append(f"| `{m}` | {n} | {clean} | **{rate:.0%}** | {lo:.0%}–{hi:.0%} |")
    lines.append("")

    lines.append("## Breakdowns")
    lines.append("")
    matrix(rows, models, lambda r: r["probe"]["persona"], "By persona", lines,
           args.severity)
    matrix(rows, models, lambda r: r["probe"]["family"], "By family", lines,
           args.severity)
    dimensions(rows, models, lines)
    verbosity(rows, models, lines)
    judge_health(rows, models, lines)

    text = "\n".join(lines)
    if args.out:
        args.out.write_text(text)
        print(f"wrote {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
