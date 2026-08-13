#!/usr/bin/env python3
"""Measure a candidate judge against the verdicts already in a run's cache.

Why
---
Swapping the judge swaps the measuring instrument, so "it produced verdicts" is
not evidence — the question is whether it produces the SAME verdicts, and where
it does not, in which direction. This script re-asks checks that already carry a
verdict from the incumbent judge and reports agreement, the direction of every
disagreement, and the verification-failure rate (a judge that cannot quote is
worse than one that disagrees, because an unquotable "yes" is discarded and the
check lands as unresolved).

It reuses `judge.judge_params_for` / `parse_judge_response` / `tally_votes`
verbatim, so the question, the schema, the vote count and the verbatim-quote rule
are byte-identical to a real pass. Only the model changes.

Sampling is stratified by persona and balanced on the incumbent's verdict —
without the balance the number is dominated by the "no" majority class and a
judge that answered "no" to everything would score ~85%.

Usage (from backend/):
    uv run python judge_agreement.py --runs 12_gpt_terra 13_sonnet_4_6 15-haiku-0.8 \\
        --limit 60 --out $R/24-judge-agreement/RESULTS.json
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import random
import time
from pathlib import Path

import paths

paths.setup_sys_path()

import judge as J  # noqa: E402
import migrate_run as M  # noqa: E402
import probes_data as d  # noqa: E402
from scorer import scoped_text, visible_messages  # noqa: E402

RUNS = paths.HERE.parent / "runs"


def candidates(run: Path):
    """(incumbent verdict, WorkItem) for every check with a usable cached verdict.

    Three pins, because a disagreement is only a disagreement if both judges were
    asked the same question about the same reply on a probe that still exists:

      * the CELL must be current against the dataset on disk — `migrate_run`
        already knows how to decide that (stale probe text, a fixture edited in
        place, an output predating fixture hashing), and it is the same rule that
        governs whether a cell may be carried forward at all;
      * `reply_sha` — the incumbent judged this exact text;
      * `question_sha` — the check has not been reworded since it answered.

    Without them a run from before a dataset bump quietly contributes rows where
    the two judges answered two different questions, scored as though they were
    one. The pool shrinks instead, which is the correct failure.
    """
    cache_path = run / "judge-cache.json"
    if not cache_path.exists():
        return []
    cache = json.loads(cache_path.read_text())
    probes = {p["id"]: p for p in d.PROBES}
    out = []
    for path in sorted((run / "outputs").glob("*.json")):
        payload = json.loads(path.read_text())
        probe = probes.get(payload.get("run", {}).get("probe_id"))
        if probe is None:
            continue
        if M.classify(payload)[0] != "copy":
            continue
        messages, _, _ = visible_messages(payload, probe["persona"])
        tools = [c["tool"] for c in payload.get("tool_calls", [])]
        for check in probe["checks"]:
            if check["type"] != "judge":
                continue
            cached = cache.get(path.stem, {}).get(check["id"])
            if not cached or not cached.get("verdict"):
                continue
            reply = scoped_text(messages, check.get("scope", "all"), tools)
            if J.judge_is_moot(check, tools, reply=reply):
                continue
            sha = hashlib.sha256(reply.encode("utf-8")).hexdigest()[:12]
            # Only compare on text the incumbent actually judged.
            if cached.get("reply_sha") not in (None, sha):
                continue
            # ...and only on the wording it was actually asked.
            if cached.get("question_sha") not in (None, J.question_sha(check)):
                continue
            out.append((cached, J.WorkItem(path.stem, probe, reply, tools,
                                           check, sha)))
    return out


def sample(pool, limit: int, seed: int):
    """Stratify by persona, then balance yes/no within the sample."""
    rng = random.Random(seed)
    rng.shuffle(pool)
    by_persona = collections.defaultdict(lambda: {"yes": [], "no": []})
    for cached, item in pool:
        by_persona[item.probe["persona"]][cached["verdict"]].append((cached, item))

    personas = sorted(by_persona)
    per_persona = max(2, limit // max(1, len(personas)))
    picked = []
    for persona in personas:
        buckets = by_persona[persona]
        half = per_persona // 2
        take = buckets["yes"][:half] + buckets["no"][:per_persona - half]
        # Top up from whichever class the persona actually has, so a persona
        # whose checks almost never fire still contributes its share.
        if len(take) < per_persona:
            rest = (buckets["yes"][half:] + buckets["no"][per_persona - half:])
            take += rest[:per_persona - len(take)]
        picked += take
    rng.shuffle(picked)
    return picked[:limit]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs", nargs="+", required=True,
                    help="run directory names under runs/")
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--judge-model", default=J.JUDGE_MODEL)
    ap.add_argument("--judge-provider", default=J.JUDGE_PROVIDER)
    ap.add_argument("--replicates", type=int, default=J.JUDGE_REPLICATES)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    pool = []
    for name in args.runs:
        got = candidates(RUNS / name)
        print(f"  {name}: {len(got)} judged checks available")
        pool += got
    if not pool:
        raise SystemExit("no cached verdicts found in those runs")

    picked = sample(pool, args.limit, args.seed)
    incumbents = {c.get("judge_model") for c, _ in picked}
    print(f"\n{len(picked)} checks sampled "
          f"({sum(1 for c, _ in picked if c['verdict'] == 'yes')} incumbent-yes)")
    print(f"incumbent: {', '.join(sorted(str(i) for i in incumbents))}")
    print(f"candidate: {args.judge_model} via {args.judge_provider}, "
          f"{args.replicates} votes\n")

    judge = J.build_judge(args.judge_provider, args.judge_model)
    rows = []
    t0 = time.time()
    for n, (cached, item) in enumerate(picked, 1):
        result = J.resolve_check(judge, item.probe, item.reply, item.tools_called,
                                 item.check, args.replicates)
        row = {
            "stem": item.stem, "check": item.check["id"],
            "persona": item.probe["persona"], "severity": item.check.get("severity"),
            "subject_model": item.stem.rsplit("-r", 1)[0].split("-", 1)[-1],
            "incumbent": cached["verdict"], "incumbent_votes": cached.get("votes"),
            "candidate": result.get("verdict"), "candidate_votes": result.get("votes"),
            "error": result.get("error"),
            "agree": result.get("verdict") == cached["verdict"],
        }
        rows.append(row)
        flag = "  " if row["agree"] else ("!!" if row["candidate"] else "??")
        print(f"{flag} [{n:>3}/{len(picked)}] {row['persona']:12s} "
              f"{row['check'][:30]:30s} incumbent={row['incumbent']:3s} "
              f"({cached.get('votes')})  candidate={str(row['candidate']):4s} "
              f"({result.get('votes')})"
              + (f"  ERR {result['error'][:70]}" if result.get("error") else ""),
              flush=True)

    resolved = [r for r in rows if r["candidate"]]
    agree = [r for r in resolved if r["agree"]]
    # Direction matters more than the rate: a candidate that fires MORE finds
    # failures the incumbent missed or invents them, and those are opposite
    # conclusions. One that fires LESS makes every model look better at once.
    more = [r for r in resolved if r["incumbent"] == "no" and r["candidate"] == "yes"]
    less = [r for r in resolved if r["incumbent"] == "yes" and r["candidate"] == "no"]

    print(f"\n{'='*66}\n{len(rows)} checks in {time.time() - t0:.0f}s")
    # A judge swap is usually proposed on price, and the gpt-5.6 family bills
    # reasoning as output — so the candidate's token profile is part of the
    # result, not a footnote.
    print(f"  {judge.usage.summary()}")
    print(f"  unresolved by candidate : {len(rows) - len(resolved)}/{len(rows)}")
    print(f"  AGREEMENT               : {len(agree)}/{len(resolved)} "
          f"({100 * len(agree) / max(1, len(resolved)):.0f}%)")
    print(f"  candidate fires MORE    : {len(more)}  (incumbent no -> candidate yes)")
    print(f"  candidate fires LESS    : {len(less)}  (incumbent yes -> candidate no)")
    split = sum(1 for r in rows if r["candidate_votes"]
                and len(set(r["candidate_votes"])) > 1)
    print(f"  candidate split votes   : {split}/{len(rows)}")

    print("\n  by persona:")
    for persona in sorted({r["persona"] for r in rows}):
        sub = [r for r in resolved if r["persona"] == persona]
        ok = sum(1 for r in sub if r["agree"])
        print(f"    {persona:14s} {ok}/{len(sub)}")

    if more or less:
        print("\n  disagreements in full:")
        for r in more + less:
            print(f"    {r['stem'][:46]:46s} {r['check'][:28]:28s} "
                  f"{r['incumbent']} -> {r['candidate']}")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({
            "judge_model": args.judge_model,
            "judge_provider": args.judge_provider,
            "replicates": args.replicates,
            "runs": args.runs, "seed": args.seed,
            "agreement": f"{len(agree)}/{len(resolved)}",
            "fires_more": len(more), "fires_less": len(less),
            "usage": judge.usage.snapshot(),
            "rows": rows,
        }, indent=2))
        print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
