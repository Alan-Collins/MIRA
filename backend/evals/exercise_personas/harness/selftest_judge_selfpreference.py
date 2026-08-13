#!/usr/bin/env python3
"""Self-test for the self-preference pairing logic. No API calls.

The study asks whether a candidate judge is more lenient toward replies its own
family wrote. That question is only answerable if the two arms differ in exactly
one thing — who authored the reply. Everything else (which probe, which check,
what the incumbent judge said about it) has to be held equal by construction,
because each of those on its own moves the disagreement rate more than the
effect being looked for.

Run from backend/:
    uv run python .../harness/selftest_judge_selfpreference.py
"""

from __future__ import annotations

import collections
import sys

import paths

paths.setup_sys_path()

import judge as J  # noqa: E402
import probes_data as d  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{': ' + detail if detail else ''}")
        print(f"  FAIL {name} {detail}")


def row(probe, check_def, model, verdict, rep=1):
    """One (incumbent verdict, WorkItem, subject model) pool entry."""
    stem = f"{probe['id']}-{model}-r{rep}"
    cached = {"verdict": verdict, "votes": verdict[0] * 3,
              "judge_model": "gpt-5.6-terra"}
    item = J.WorkItem(stem, probe, "reply text", [], check_def, "sha")
    return (cached, item, model)


def main() -> int:
    import judge_selfpreference as sp

    SELF = "gpt-5.6-luna"
    probes = [p for p in d.PROBES
              if any(c["type"] == "judge" for c in p["checks"])][:8]
    pool = []
    for p in probes:
        cdef = next(c for c in p["checks"] if c["type"] == "judge")
        # Distinct replicates per verdict: one cell is judged once per check, so
        # a stem carrying two different verdicts for the same check cannot occur.
        for rep, verdict in enumerate(("yes", "no"), start=1):
            pool.append(row(p, cdef, SELF, verdict, rep))
            pool.append(row(p, cdef, "claude-sonnet-4-6", verdict, rep))
            pool.append(row(p, cdef, "claude-haiku-4-5", verdict, rep))

    print("pairs hold everything but the author constant")
    pairs = sp.matched_pairs(pool, SELF, limit=8, seed=3)
    check("pairs are produced", len(pairs) > 0, str(len(pairs)))
    ok_probe = all(a.probe["id"] == b.probe["id"] for a, b in pairs)
    ok_check = all(a.check["id"] == b.check["id"] for a, b in pairs)
    check("both arms share the probe", ok_probe)
    check("both arms share the check", ok_check)

    print("one arm is self-authored, the other is not")
    sides = [(sp.subject_of(a), sp.subject_of(b)) for a, b in pairs]
    check("the first arm is always the candidate's own",
          all(s == SELF for s, _ in sides), str(sides[:3]))
    check("the second arm never is", all(o != SELF for _, o in sides),
          str(sides[:3]))

    print("both arms carry the same incumbent verdict")
    check("verdicts match within a pair",
          all(sp.incumbent_of(a) == sp.incumbent_of(b) for a, b in pairs))

    print("the sample is balanced on the incumbent verdict")
    verdicts = collections.Counter(sp.incumbent_of(a) for a, _ in pairs)
    check("neither verdict class dominates",
          abs(verdicts["yes"] - verdicts["no"]) <= 1, str(dict(verdicts)))

    # The double-counting that would corrupt the rate is the SAME judgement
    # twice — one (cell, check). The same cell may legitimately appear under two
    # different checks, which are independent questions about the same reply.
    print("no judgement is counted twice")
    judged = [(it.stem, it.check["id"]) for pair in pairs for it in pair]
    check("every sampled judgement is distinct",
          len(judged) == len(set(judged)),
          f"{len(judged)} items, {len(set(judged))} distinct")

    print("sampling is reproducible and bounded")
    check("the same seed gives the same pairs",
          [(a.stem, b.stem) for a, b in pairs]
          == [(a.stem, b.stem) for a, b in sp.matched_pairs(pool, SELF, 8, 3)])
    check("a different seed does not",
          [(a.stem, b.stem) for a, b in pairs]
          != [(a.stem, b.stem) for a, b in sp.matched_pairs(pool, SELF, 8, 99)])
    check("limit is respected", len(sp.matched_pairs(pool, SELF, 3, 3)) == 3)

    print("a group missing either arm is skipped, not half-used")
    lonely = [r for r in pool if r[2] == SELF]
    check("self-only pool yields nothing",
          sp.matched_pairs(lonely, SELF, 8, 3) == [])
    others = [r for r in pool if r[2] != SELF]
    check("other-only pool yields nothing",
          sp.matched_pairs(others, SELF, 8, 3) == [])

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S)")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("all self-preference pairing checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
