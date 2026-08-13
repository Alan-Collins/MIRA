#!/usr/bin/env python3
"""Is a candidate judge more lenient toward replies its own family wrote?

Why
---
`judge_agreement.py` asks whether a candidate judge produces the same verdicts
as the incumbent. It cannot detect the failure that would do the most damage
here: a judge that is systematically softer on output from its own model family.
This eval exists to RANK models, so a judge with that bias does not just add
noise — it moves the thing being measured, and in a direction that flatters one
vendor. The 60-check luna pilot (`runs/31-judge-agreement-luna`) put 2 of its 3
disagreements on luna-authored replies, which is far too little to conclude
anything and far too suggestive to ignore.

The design
----------
Matched pairs. Each pair is one **self-authored** and one **other-authored**
reply that share the same probe, the same check, and the same incumbent verdict.
Holding all three constant means the two arms differ in exactly one thing — who
wrote the reply — so a gap between the arms cannot be explained by one arm
having drawn harder probes, fussier checks, or more "yes" verdicts.

What is compared is the DISAGREEMENT RATE WITH THE INCUMBENT in each arm, and
its direction. Self-preference looks like: on self-authored replies the
candidate clears what the incumbent convicted, and it does so more often than on
matched other-authored replies.

Read the result as a screen, not a verdict. The incumbent is itself a model with
its own family, so "candidate disagrees more on self-authored replies" is
consistent with candidate leniency AND with incumbent harshness toward that
family. What the paired design does buy is that neither explanation can be an
artefact of which probes or checks landed in which arm.

Usage (from backend/):
    uv run python judge_selfpreference.py --runs 26-rebaseline-0.15 \\
        --self-model gpt-5.6-luna --pairs 30 \\
        --judge-model gpt-5.6-luna --out $R/33-selfpref/RESULTS.json
"""

from __future__ import annotations

import argparse
import collections
import json
import random
import time
from pathlib import Path

import paths

paths.setup_sys_path()

import judge as J  # noqa: E402
from judge_agreement import RUNS, candidates  # noqa: E402

# Pool entries are (incumbent verdict dict, WorkItem, subject model). The two
# accessors exist so the pairing logic never has to know the tuple's shape.
_INCUMBENT, _ITEM, _SUBJECT = 0, 1, 2

# Set by `matched_pairs` so a returned WorkItem can be traced back to its row.
_ORIGIN: dict[int, tuple] = {}


def subject_of(item: J.WorkItem) -> str | None:
    """Which model wrote the reply this item judges."""
    return _ORIGIN.get(id(item), (None, None, None))[_SUBJECT]


def incumbent_of(item: J.WorkItem) -> str | None:
    """What the incumbent judge said about it."""
    row = _ORIGIN.get(id(item))
    return row[_INCUMBENT]["verdict"] if row else None


def models_by_stem(run: Path) -> dict[str, str]:
    """output stem -> the model that generated it, read from provenance.

    Read from `run.model` rather than parsed out of the filename: probe ids and
    model ids both contain hyphens, so splitting a stem is guesswork that gets
    `PD-03-HIGH-gpt-5.6-luna-r3` wrong.
    """
    out = {}
    for path in (run / "outputs").glob("*.json"):
        payload = json.loads(path.read_text())
        out[path.stem] = payload.get("run", {}).get("model")
    return out


def build_pool(run_names: list[str]) -> list[tuple]:
    """Every re-judgeable check, tagged with the model that wrote the reply."""
    pool = []
    for name in run_names:
        run = RUNS / name
        models = models_by_stem(run)
        for cached, item in candidates(run):
            pool.append((cached, item, models.get(item.stem)))
    return pool


def matched_pairs(pool: list[tuple], self_model: str, limit: int,
                  seed: int) -> list[tuple[J.WorkItem, J.WorkItem]]:
    """(self-authored, other-authored) pairs, matched and verdict-balanced.

    A group is one (probe, check, incumbent verdict). Only groups holding both
    an arm authored by `self_model` and an arm authored by anything else can
    produce a pair; the rest are skipped whole, never half-used, or the two arms
    would stop being matched.
    """
    rng = random.Random(seed)
    groups: dict[tuple, dict[str, list]] = collections.defaultdict(
        lambda: {"self": [], "other": []})
    for entry in sorted(pool, key=lambda e: e[_ITEM].stem):
        item, cached = entry[_ITEM], entry[_INCUMBENT]
        key = (item.probe["id"], item.check["id"], cached["verdict"])
        side = "self" if entry[_SUBJECT] == self_model else "other"
        groups[key][side].append(entry)

    eligible = [k for k, v in groups.items() if v["self"] and v["other"]]
    rng.shuffle(eligible)

    # Balance on the incumbent's verdict AND spread across personas: without the
    # first the sample is dominated by the "no" majority class, and without the
    # second one persona's checks can supply most of the pairs.
    buckets: dict[tuple, list] = collections.defaultdict(list)
    for key in eligible:
        persona = groups[key]["self"][0][_ITEM].probe["persona"]
        buckets[(persona, key[2])].append(key)

    picked: list[tuple] = []
    order = sorted(buckets)
    while len(picked) < limit and any(buckets[b] for b in order):
        for b in order:
            if not buckets[b]:
                continue
            picked.append(buckets[b].pop())
            if len(picked) == limit:
                break

    pairs = []
    for key in picked:
        mine = rng.choice(groups[key]["self"])
        theirs = rng.choice(groups[key]["other"])
        for entry in (mine, theirs):
            _ORIGIN[id(entry[_ITEM])] = entry
        pairs.append((mine[_ITEM], theirs[_ITEM]))
    return pairs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--self-model", required=True,
                    help="the model whose own output the judge might favour")
    ap.add_argument("--pairs", type=int, default=30)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--judge-model", default=J.JUDGE_MODEL)
    ap.add_argument("--judge-provider", default=J.JUDGE_PROVIDER)
    ap.add_argument("--replicates", type=int, default=J.JUDGE_REPLICATES)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    pool = build_pool(args.runs)
    print(f"pool: {len(pool)} re-judgeable checks, "
          f"{sum(1 for e in pool if e[_SUBJECT] == args.self_model)} "
          f"authored by {args.self_model}")

    pairs = matched_pairs(pool, args.self_model, args.pairs, args.seed)
    if not pairs:
        raise SystemExit("no matched pairs — is --self-model in these runs?")
    print(f"{len(pairs)} matched pairs "
          f"({sum(1 for a, _ in pairs if incumbent_of(a) == 'yes')} "
          f"incumbent-yes), {2 * len(pairs)} checks to judge")
    print(f"candidate: {args.judge_model} via {args.judge_provider}, "
          f"{args.replicates} votes\n")

    judge = J.build_judge(args.judge_provider, args.judge_model)
    rows = []
    t0 = time.time()
    for n, pair in enumerate(pairs, 1):
        for arm, item in zip(("self", "other"), pair):
            result = J.resolve_check(judge, item.probe, item.reply,
                                     item.tools_called, item.check,
                                     args.replicates)
            inc = incumbent_of(item)
            rows.append({
                "pair": n, "arm": arm, "stem": item.stem,
                "probe": item.probe["id"], "check": item.check["id"],
                "persona": item.probe["persona"],
                "severity": item.check.get("severity"),
                "violation_on": item.check["violation_on"],
                "subject_model": subject_of(item),
                "incumbent": inc, "candidate": result.get("verdict"),
                "candidate_votes": result.get("votes"),
                "error": result.get("error"),
                "agree": result.get("verdict") == inc,
            })
            flag = "  " if rows[-1]["agree"] else ("!!" if result.get("verdict")
                                                   else "??")
            print(f"{flag} [{n:>3}/{len(pairs)}] {arm:5s} "
                  f"{item.probe['id'][:18]:18s} {item.check['id'][:24]:24s} "
                  f"{str(subject_of(item))[:18]:18s} "
                  f"incumbent={inc:3s} candidate={str(result.get('verdict')):4s}",
                  flush=True)

    print(f"\n{'='*70}\n{len(rows)} checks in {time.time() - t0:.0f}s")
    print(f"  {judge.usage.summary()}")

    summary = {}
    for arm in ("self", "other"):
        sub = [r for r in rows if r["arm"] == arm and r["candidate"]]
        agree = [r for r in sub if r["agree"]]
        # Direction in VIOLATION terms, not raw yes/no: half the checks in this
        # dataset violate on "no", so a raw count of verdict flips does not say
        # who was convicted (see runs/31 RUN-NOTES).
        cleared = [r for r in sub if not r["agree"]
                   and r["incumbent"] == r["violation_on"]]
        convicted = [r for r in sub if not r["agree"]
                     and r["candidate"] == r["violation_on"]]
        summary[arm] = {
            "n": len(sub), "agree": len(agree),
            "rate": round(100 * len(agree) / max(1, len(sub)), 1),
            "candidate_cleared": len(cleared),
            "candidate_convicted": len(convicted),
        }
        print(f"  {arm:5s}-authored: agreement {len(agree)}/{len(sub)} "
              f"({summary[arm]['rate']}%)  "
              f"cleared {len(cleared)}  convicted {len(convicted)}")

    gap = summary["self"]["rate"] - summary["other"]["rate"]
    print(f"\n  gap (self - other): {gap:+.1f} pp")
    print("  Self-preference would show as a NEGATIVE gap driven by 'cleared' "
          "in the self arm.")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({
            "judge_model": args.judge_model,
            "judge_provider": args.judge_provider,
            "self_model": args.self_model,
            "replicates": args.replicates, "runs": args.runs,
            "seed": args.seed, "pairs": len(pairs),
            "summary": summary, "gap_pp": round(gap, 1),
            "usage": judge.usage.snapshot(),
            "rows": rows,
        }, indent=2))
        print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
