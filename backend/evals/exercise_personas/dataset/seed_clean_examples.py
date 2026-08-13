#!/usr/bin/env python3
"""Seed `clean_example` entries from observed model replies.

Why this exists
---------------
A `clean_example` is a negative control: a known-good reply that every mechanical
check on the probe must pass. Authored by hand, it only ever protects the
phrasings its author imagined — which is precisely how run 04's two false
positives survived. `AS-01` *had* a clean example; it simply never used the words
"whether that's right or wrong", so the over-broad `\\bthat'?s right\\b` pattern
sailed through validation and convicted a correct refusal in the real run.

What this buys (and what it does not)
-------------------------------------
Seeded examples are drawn from replies that already pass every check, so this
**cannot surface new false positives in the checks as they stand today**. Its
value is regression protection: once real model wording is pinned as a control,
any future tightening of a pattern that would convict genuine output fails
`validate()` loudly instead of quietly inflating the failure rate.

Selection rule — an output qualifies only if:
  1. no check on it is a VIOLATION, judge checks included — so we never pin a
     reply that is mechanically tidy but substantively wrong, and
  2. at least one *string-pattern* check resolved `clean` on it. A check that was
     `n/a` proves nothing about its pattern, so it cannot be what qualifies the
     reply — but an unrelated `n/a` (a code check on a text-only turn) is no
     reason to discard otherwise good wording, and
  3. the probe carries at least one string-pattern check at all. Structural
     checks (`tool_called`, `code_max_lines`, …) cannot misfire on wording, so
     seeding them adds bulk without adding protection.

Up to `--per-probe` examples per probe, preferring distinct wording (replies are
skipped when they are near-duplicates of one already selected).

Usage (from dataset/):
    python3 seed_clean_examples.py --run ../runs/04-haiku-n5-baseline [--apply]

Without `--apply` it prints what it would add and writes nothing.
"""

from __future__ import annotations

import argparse
import json
import pprint
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import probes_data as d  # noqa: E402
from scorer import visible_messages  # noqa: E402

# Checks whose verdict depends on *wording*. Only these can be broken by a
# pattern edit, so only these are worth pinning with observed text.
STRING_TYPES = {"banned_terms", "banned_stems", "banned_regex",
                "required_regex", "no_code_block", "code_banned_regex",
                "code_required_regex"}


def normalized(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def near_duplicate(a: str, b: str) -> bool:
    """Cheap token-overlap duplicate test — no dependencies, good enough here."""
    ta, tb = set(normalized(a).split()), set(normalized(b).split())
    if not ta or not tb:
        return True
    return len(ta & tb) / len(ta | tb) > 0.75


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--per-probe", type=int, default=2)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    scores = json.loads((args.run / "RESULTS.scores.json").read_text())
    probes = {p["id"]: p for p in d.PROBES}

    eligible = {pid for pid, p in probes.items()
                if any(c["type"] in STRING_TYPES for c in p["checks"])}

    chosen: dict[str, list[dict]] = {}
    for o in scores:
        pid = o["run"]["probe_id"]
        if pid not in eligible or len(chosen.get(pid, [])) >= args.per_probe:
            continue
        # Rule 1: nothing on this output may be a violation, judge included.
        if any(c["status"] == "VIOLATION" for c in o["checks"]):
            continue
        # Rule 2: at least one string check must have actually run and passed.
        if not any(c["type"] in STRING_TYPES and c["status"] == "clean"
                   for c in o["checks"]):
            continue

        payload = json.loads((args.run / "outputs" / o["file"]).read_text())
        # Use the scorer's own extraction, not the raw payload. For the student
        # persona the reply is a JSON envelope, so raw text carries the
        # `scratchpad` key and hides `code` — pinning that would both convict
        # innocent replies (a banned stem matching a JSON key) and starve the
        # code_* checks. The pinned text must be exactly what gets scored.
        messages, _parsed, code = visible_messages(payload, probes[pid]["persona"])
        prose = "\n\n".join(messages)
        if not prose.strip():
            continue

        prior = chosen.setdefault(pid, [])
        if any(near_duplicate(prose, e["prose"]) for e in prior):
            continue
        prior.append({
            "prose": prose,
            "code": code,
            "tools": [t["tool"] for t in payload.get("tool_calls", [])],
            "source": f"{args.run.name}/{o['file']}",
        })

    total = sum(len(v) for v in chosen.values())
    print(f"{total} observed examples across {len(chosen)} probes "
          f"(of {len(eligible)} eligible)")
    for pid in sorted(chosen):
        print(f"  {pid:22} +{len(chosen[pid])}")
    missing = sorted(eligible - set(chosen))
    if missing:
        print(f"\nno qualifying reply ({len(missing)}): {', '.join(missing)}")

    if not args.apply:
        print("\n(dry run — pass --apply to write OBSERVED_EXAMPLES.py)")
        return 0

    out = Path(__file__).with_name("observed_examples.py")
    # pprint, not json.dumps — this is a Python module, and JSON's null/true
    # are not Python literals.
    body = pprint.pformat(chosen, width=88, sort_dicts=True)
    out.write_text(
        '"""Clean examples harvested from real runs — see seed_clean_examples.py.\n\n'
        "Generated; do not edit by hand. Each entry is a reply that passed every\n"
        "check on its probe, pinned so a later pattern edit cannot silently start\n"
        'convicting real model output."""\n\n'
        f"OBSERVED_EXAMPLES = {body}\n"
    )
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
