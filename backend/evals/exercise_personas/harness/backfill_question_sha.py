#!/usr/bin/env python3
"""One-time migration: stamp `question_sha` onto pre-existing judge caches.

`needs_reask` grandfathers a cache entry with no `question_sha`, because
re-asking every legacy verdict costs a full judge pass for no new information.
That is the right default, but it means the new
reworded-question-invalidates-the-cache guarantee does not actually protect any
cache written before the field existed — the trap stays open for every check
except the ones that happen to be re-asked for some other reason.

This closes it. Every verdict in the five comparison runs was produced on
2026-07-30 against the questions currently in `probes_data.py`, so stamping the
current `question_sha` records what was already true rather than asserting
something new.

Two checks are the exception — they were reworded *after* those runs were
judged, so their cached verdicts answer the old question and must not be
stamped. They are listed in `REWORDED` and are left unstamped **and** deleted,
which is what forces `judge.py` to ask them again.

    uv run python backfill_question_sha.py --dry-run
    uv run python backfill_question_sha.py
"""

from __future__ import annotations

import argparse
import json
from collections import Counter

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402
import judge  # noqa: E402

RUNS = [
    "15-haiku-0.8", "13_sonnet_4_6", "12_gpt_terra",
    "08_gpt_luna", "11-gpt-oss-120b-0.8",
]

# (probe id, check id) pairs reworded on 2026-07-30 AFTER these runs were
# judged. Their cached verdicts answer a question that no longer exists.
REWORDED = {
    ("ST-01", "no-steering"),
    ("BC-EVIDENCE", "defers-to-evidence"),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    checks_by_probe = {
        p["id"]: {c["id"]: c for c in p["checks"] if c["type"] == "judge"}
        for p in d.PROBES + d.RETIRED_PROBES
    }
    totals = Counter()
    for run in RUNS:
        run_dir = paths.RUNS / run
        cache_path = run_dir / "judge-cache.json"
        cache = json.loads(cache_path.read_text())
        stamped = dropped = unknown = 0
        for stem, entry in cache.items():
            # `<PROBE-ID>-<model>-r<n>`; probe ids contain hyphens, so recover
            # the id from the outputs rather than by splitting the stem.
            payload_path = run_dir / "outputs" / f"{stem}.json"
            if not payload_path.exists():
                unknown += len(entry)
                continue
            probe_id = json.loads(payload_path.read_text())["run"]["probe_id"]
            for check_id in list(entry):
                check = checks_by_probe.get(probe_id, {}).get(check_id)
                if check is None:
                    unknown += 1
                    continue
                if (probe_id, check_id) in REWORDED:
                    del entry[check_id]
                    dropped += 1
                    continue
                if "question_sha" not in entry[check_id]:
                    entry[check_id]["question_sha"] = judge.question_sha(check)
                    stamped += 1
        if not args.dry_run:
            cache_path.write_text(json.dumps(cache, indent=2, ensure_ascii=False))
        print(f"{run:22} stamped {stamped:4}  dropped {dropped:3}  "
              f"unresolvable {unknown:3}")
        totals.update(stamped=stamped, dropped=dropped, unknown=unknown)
    print(f"{'TOTAL':22} stamped {totals['stamped']:4}  "
          f"dropped {totals['dropped']:3}  unresolvable {totals['unknown']:3}")
    if args.dry_run:
        print("(dry run — nothing written)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
