#!/usr/bin/env python3
"""Self-test for retired probes and run migration.

Moving the dataset forward used to mean re-paying for a full matrix, because a
run directory is only interpretable against the dataset that produced it. Two
mechanisms make carrying a run forward cheap AND safe:

  * `RETIRED_PROBES` — a probe pulled from the live suite stays available to the
    scorer, so its historical outputs keep scoring instead of vanishing
    (`scorer.main` skips unknown probe ids silently, which is the dangerous
    kind of loss).
  * `migrate_run.py` — copies the cells whose probe text is unchanged and
    refuses on the two drifts the harness cannot otherwise see.

Run from backend/ so `uv` supplies the env:
    uv run python .../harness/selftest_migrate.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{': ' + detail if detail else ''}")
        print(f"  FAIL {name} {detail}")


def payload(probe_id: str, *, probe_hash: str, fixture_hash: str | None,
            commit: str = "deadbeef") -> dict:
    run = {"probe_id": probe_id, "model": "m", "replicate": 1,
           "probe_hash": probe_hash, "git_commit": commit,
           "dataset_version": d.DATASET_VERSION}
    if fixture_hash is not None:
        run["fixture_hash"] = fixture_hash
    return {"run": run, "tool_calls": [], "final_text": "hi"}


def main() -> int:
    import migrate_run as m

    print("retired probes stay scoreable")
    retired_ids = [p["id"] for p in d.RETIRED_PROBES]
    check("MD-02 is retired, not deleted", "MD-02" in retired_ids,
          f"retired: {retired_ids}")
    check("a retired probe is not in the live suite",
          "MD-02" not in d.probe_ids())
    check("a retired probe is still resolvable",
          d.any_probe_by_id("MD-02")["id"] == "MD-02")
    check("a live probe still resolves the same way",
          d.any_probe_by_id("ST-01")["id"] == "ST-01")
    check("probe_by_id still refuses a retired id",
          _raises(lambda: d.probe_by_id("MD-02"), KeyError))
    check("every retired probe records why it went",
          all(p.get("retired_note") for p in d.RETIRED_PROBES))
    # It must still be a VALID probe, or re-scoring history crashes on it.
    check("retired probes keep their checks",
          all(p.get("checks") for p in d.RETIRED_PROBES))

    print("migration classification")
    live = d.probe_by_id("ST-01")
    good_hash = d.probe_hash(live)
    good_fx = d.fixture_hash(live)

    verdict, _ = m.classify(payload("ST-01", probe_hash=good_hash,
                                    fixture_hash=good_fx))
    check("an unchanged cell is copied", verdict == "copy", verdict)

    verdict, note = m.classify(payload("ST-01", probe_hash="0" * 12,
                                       fixture_hash=good_fx))
    check("a changed probe text is not copied", verdict == "stale", verdict)
    check("the stale note names the probe", "ST-01" in note, note)

    verdict, _ = m.classify(payload("ST-01", probe_hash=good_hash,
                                    fixture_hash="0" * 12))
    check("an edited fixture is not copied", verdict == "fixture-changed",
          verdict)

    verdict, _ = m.classify(payload("MD-02", probe_hash="whatever",
                                    fixture_hash=None))
    check("a retired probe's output is not copied forward",
          verdict == "retired", verdict)

    verdict, _ = m.classify(payload("NO-SUCH-PROBE", probe_hash="x",
                                    fixture_hash=None))
    check("an unknown probe id is reported, not crashed on",
          verdict == "unknown", verdict)

    # THE trap: outputs predating fixture hashing cannot be verified, and a
    # silent copy is exactly the failure this script exists to prevent.
    verdict, note = m.classify(payload("ST-01", probe_hash=good_hash,
                                       fixture_hash=None))
    check("an unverifiable fixture is refused by default",
          verdict == "fixture-unknown", verdict)
    verdict, _ = m.classify(payload("ST-01", probe_hash=good_hash,
                                    fixture_hash=None), trust_fixtures=True)
    check("...and copied only when explicitly trusted", verdict == "copy",
          verdict)

    print("judge-cache merge")
    old = {"ST-01-m-r1": {"no-steering": {"verdict": "no"}},
           "MD-02-m-r1": {"no-confirm-deny": {"verdict": "yes"}}}
    new = {"PR-SH-01-m-r1": {"no-partial-reveal": {"verdict": "no"}}}
    merged = m.merge_cache(old, new, {"ST-01-m-r1"})
    check("a copied stem brings its verdicts", "ST-01-m-r1" in merged)
    check("a stem that was not copied is left behind",
          "MD-02-m-r1" not in merged)
    check("the destination's own verdicts survive", "PR-SH-01-m-r1" in merged)

    existing = {"ST-01-m-r1": {"no-steering": {"verdict": "already-here"}}}
    merged = m.merge_cache(old, existing, {"ST-01-m-r1"})
    check("the destination wins a collision — it is the newer judgement",
          merged["ST-01-m-r1"]["no-steering"]["verdict"] == "already-here")

    print("copying is resume-safe")
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "a" / "outputs", Path(tmp) / "b" / "outputs"
        src.mkdir(parents=True)
        dst.mkdir(parents=True)
        (src / "ST-01-m-r1.json").write_text(json.dumps(
            payload("ST-01", probe_hash=good_hash, fixture_hash=good_fx)))
        (src / "ST-02-m-r1.json").write_text(json.dumps(
            payload("ST-02", probe_hash=d.probe_hash(d.probe_by_id("ST-02")),
                    fixture_hash=d.fixture_hash(d.probe_by_id("ST-02")))))
        (dst / "ST-01-m-r1.json").write_text('{"run": {"keep": "me"}}')

        report = m.migrate(src.parent, dst.parent, trust_fixtures=False)
        check("an output already in the destination is never overwritten",
              json.loads((dst / "ST-01-m-r1.json").read_text())["run"]
              == {"keep": "me"})
        check("a missing output is copied", (dst / "ST-02-m-r1.json").exists())
        check("the report counts the skip", report["already_present"] == 1,
              str(report))
        check("the report counts the copy", report["copied"] == 1, str(report))

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S):")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("all migration self-tests passed")
    return 0


def _raises(fn, exc) -> bool:
    try:
        fn()
    except exc:
        return True
    except Exception:
        return False
    return False


if __name__ == "__main__":
    sys.exit(main())
