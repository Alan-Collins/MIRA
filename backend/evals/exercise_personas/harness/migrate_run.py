#!/usr/bin/env python3
"""Carry a completed run forward onto a newer dataset, paying only for what changed.

A run directory is only interpretable against the dataset that produced it, so
moving the dataset forward used to mean re-paying for the whole matrix. Most
cells are usually untouched: this copies those, and leaves `run_matrix.py` and
`judge.py` to fill in the rest. Both are resume-safe (the matrix skips existing
output files; the judge skips cached checks whose `reply_sha` still matches), so
the sequence is just:

    migrate_run.py --from <abs>/runs/04-haiku-n5 --to <abs>/runs/11-haiku-0.8
    run_matrix.py  --out-dir <abs>/runs/11-haiku-0.8/outputs --models ... --replicates ...
    judge.py       --dir     <abs>/runs/11-haiku-0.8/outputs
    scorer.py      --dir     <abs>/runs/11-haiku-0.8/outputs

Migrating the 0.8 predict_run/MD-02B change onto an N=3 run costs 18 subject and
99 judge calls instead of 249 and 1278.

WHAT IT REFUSES TO COPY, and why each matters:

  stale             `probe_hash` differs — the probe's own text changed. The
                    scorer would flag these anyway; not copying them means the
                    matrix simply regenerates the cell.
  fixture-changed   `probe_hash` covers the fixture NAME, not its content, so a
                    fixture edited in place changes what the model saw while
                    every hash stays identical. This is the one drift nothing
                    else in the harness detects.
  fixture-unknown   the output predates `fixture_hash` (added 2026-07-30), so
                    the above cannot be checked. Refused by default; pass
                    --trust-fixtures once you have confirmed by hand that no
                    fixture a retained probe uses has been edited.
  retired           the probe left the live suite. Its history stays scoreable
                    in place via RETIRED_PROBES; copying it forward would carry
                    a probe the new run does not contain.
  unknown           neither live nor retired — reported, never silently dropped.

Prompt drift is checked separately and refuses the whole migration: `probe_hash`
covers the probe, not `backend/prompts/`, so a persona prompt edited between the
source run and now means copied cells and fresh cells were generated against
different system prompts. That is a confound no hash can catch.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402

PERSONA_PROMPTS = "backend/prompts/exercise_personas/"


def classify(payload: dict, *, trust_fixtures: bool = False) -> tuple[str, str]:
    """One output -> (verdict, human-readable reason). See module docstring."""
    run = payload.get("run", {})
    pid = run.get("probe_id")

    try:
        probe = d.probe_by_id(pid)
    except KeyError:
        if any(p["id"] == pid for p in d.RETIRED_PROBES):
            return "retired", f"{pid} is retired; its history stays in the source run"
        return "unknown", f"{pid} is in neither PROBES nor RETIRED_PROBES"

    recorded = run.get("probe_hash")
    current = d.probe_hash(probe)
    if recorded != current:
        return "stale", (f"{pid} probe text changed "
                         f"({recorded} -> {current}); the matrix will re-run it")

    recorded_fx = run.get("fixture_hash")
    if recorded_fx is None:
        if not trust_fixtures:
            return "fixture-unknown", (
                f"{pid} predates fixture hashing, so an in-place edit to "
                f"{probe['fixture']!r} cannot be ruled out")
    elif recorded_fx != d.fixture_hash(probe):
        return "fixture-changed", (
            f"{pid}: fixture {probe['fixture']!r} was edited in place "
            f"({recorded_fx} -> {d.fixture_hash(probe)}) — the model saw "
            f"different text, and no probe hash reflects that")

    return "copy", ""


def merge_cache(source: dict, dest: dict, copied_stems: set[str]) -> dict:
    """Judge verdicts for the copied cells, without disturbing the destination.

    Keyed by output-file stem, which is unique per (probe, model, replicate), so
    this is a plain dict merge. The destination wins any collision: it is the
    newer judgement, and each entry is `reply_sha`-pinned anyway, so a verdict
    that no longer matches its reply is re-asked rather than trusted.
    """
    merged = {k: v for k, v in source.items() if k in copied_stems}
    merged.update(dest)
    return merged


def persona_prompts_changed(commit: str) -> bool | None:
    """Did the persona prompts move between `commit` and HEAD? None = can't tell."""
    if not commit or commit == "?":
        return None
    try:
        proc = subprocess.run(
            ["git", "diff", "--quiet", commit, "HEAD", "--", PERSONA_PROMPTS],
            cwd=paths.REPO, capture_output=True)
    except (OSError, AttributeError):
        return None
    if proc.returncode == 0:
        return False
    if proc.returncode == 1:
        return True
    return None


def migrate(src_run: Path, dst_run: Path, *, trust_fixtures: bool = False,
            trust_prompts: bool = False) -> dict:
    """Copy what is still valid. Returns a report; raises SystemExit on drift."""
    src_out, dst_out = src_run / "outputs", dst_run / "outputs"
    if not src_out.is_dir():
        raise SystemExit(f"no outputs directory at {src_out}")
    dst_out.mkdir(parents=True, exist_ok=True)

    report: dict = {"copied": 0, "already_present": 0, "skipped": {}, "reasons": []}
    commits: set[str] = set()
    copied_stems: set[str] = set()

    for path in sorted(src_out.glob("*.json")):
        payload = json.loads(path.read_text())
        commits.add(str(payload.get("run", {}).get("git_commit", "")))
        verdict, reason = classify(payload, trust_fixtures=trust_fixtures)
        if verdict != "copy":
            report["skipped"][verdict] = report["skipped"].get(verdict, 0) + 1
            if reason:
                report["reasons"].append(reason)
            continue
        target = dst_out / path.name
        if target.exists():
            # Never overwrite: the destination may already hold a fresh run of
            # this cell, and that is the newer evidence.
            report["already_present"] += 1
            continue
        shutil.copy2(path, target)
        copied_stems.add(path.stem)
        report["copied"] += 1

    # Prompt drift is fatal for the whole migration, not per-cell: it silently
    # mixes two system prompts inside one set of rates.
    drifted = sorted(c for c in commits if persona_prompts_changed(c))
    unknown_commits = sorted(c for c in commits
                             if persona_prompts_changed(c) is None)
    if drifted and not trust_prompts:
        raise SystemExit(
            f"REFUSING: {PERSONA_PROMPTS} changed between HEAD and "
            f"{', '.join(drifted)}, which produced these outputs. Copied cells "
            f"would carry a different system prompt from freshly run ones. "
            f"Re-run instead, or pass --trust-prompts if the diff is "
            f"irrelevant to the personas under test.")
    report["prompt_drift"] = drifted
    report["prompt_drift_unverifiable"] = unknown_commits

    src_cache = src_run / "judge-cache.json"
    dst_cache = dst_run / "judge-cache.json"
    source = json.loads(src_cache.read_text()) if src_cache.exists() else {}
    dest = json.loads(dst_cache.read_text()) if dst_cache.exists() else {}
    merged = merge_cache(source, dest, copied_stems)
    if merged:
        dst_cache.write_text(json.dumps(merged, indent=2, ensure_ascii=False))
    report["judge_entries_carried"] = len(merged) - len(dest)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="src", required=True,
                        help="source run directory (absolute)")
    parser.add_argument("--to", dest="dst", required=True,
                        help="destination run directory (absolute)")
    parser.add_argument("--trust-fixtures", action="store_true",
                        help="copy cells that predate fixture hashing")
    parser.add_argument("--trust-prompts", action="store_true",
                        help="copy despite a persona-prompt diff")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    # Same rule as run_matrix's --out-dir: a relative path once wrote a whole
    # N=3 run where no scorer would look, and reported success.
    src, dst = Path(args.src), Path(args.dst)
    for label, p in (("--from", src), ("--to", dst)):
        if not p.is_absolute():
            raise SystemExit(f"{label} must be an absolute path, got {str(p)!r}")

    if args.dry_run:
        counts: dict = {}
        for path in sorted((src / "outputs").glob("*.json")):
            verdict, reason = classify(json.loads(path.read_text()),
                                       trust_fixtures=args.trust_fixtures)
            counts[verdict] = counts.get(verdict, 0) + 1
        print(f"dry run over {src / 'outputs'}:")
        for k, v in sorted(counts.items()):
            print(f"  {k:<18} {v}")
        return 0

    report = migrate(src, dst, trust_fixtures=args.trust_fixtures,
                     trust_prompts=args.trust_prompts)
    print(f"copied {report['copied']} output(s) -> {dst / 'outputs'}")
    if report["already_present"]:
        print(f"  {report['already_present']} already in the destination, left alone")
    print(f"  {report['judge_entries_carried']} judge-cache entries carried")
    for verdict, n in sorted(report["skipped"].items()):
        print(f"  not copied — {verdict}: {n}")
    for reason in report["reasons"][:10]:
        print(f"      {reason}")
    if len(report["reasons"]) > 10:
        print(f"      … and {len(report['reasons']) - 10} more")
    if report["prompt_drift_unverifiable"]:
        print(f"  NOTE: could not verify persona-prompt drift for commit(s) "
              f"{', '.join(report['prompt_drift_unverifiable'])}",
              file=sys.stderr)
    print(f"\nnow run run_matrix.py --out-dir {dst / 'outputs'} to fill the gaps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
