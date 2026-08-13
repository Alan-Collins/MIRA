"""Staging area for probes not yet merged into the live dataset.

**Currently empty.** Its 9 probes were merged at `DATASET_VERSION` 0.13
(2026-07-31); the module is kept because the workflow earned its place, not for
the probes it once held.

Why stage at all — the 0.13 batch is the argument. Staged probes are validated by
the live validator, rendered at production parity, and *run* before they touch
`probes_data.py`. That sequence caught, before merge:

  - three checks one notch too broad (this dataset's signature defect), one of
    which manufactured a fake "unstable cell" by matching two phrasings of a
    disclosure and missing a third;
  - a probe whose premise could not hold, because the model declined to call the
    tool its check required;
  - a manager-directive probe that contradicted an absolute rule in the persona
    prompt, and so measured nothing a ladder could interpret.

None of those would have been visible from `validate()` alone.

## Using it for the next batch

1. Put fixtures in `STAGING_FIXTURES` and probes in `STAGING_PROBES` below.
2. `python3 probes_staging.py` — validates via `probes_data.validate()` itself,
   spliced in-process, so a staged probe clears exactly the bar a live one does.
3. Run them: `--staged` is accepted by `run_probe.py`, `run_matrix.py`,
   `judge.py` and `scorer.py`. Without it they stay invisible.
4. Merge: move the entries into `probes_data.PROBES` / `FIXTURES`, bump
   `DATASET_VERSION`, and **verify every pre-existing `probe_hash` is unchanged**
   — that check is what makes a merge auditable rather than hopeful.

Two merge hazards the 0.13 batch hit, both silent without that verification:

  - **Constant-name collisions.** A staged constant sharing a name with a live one
    is shadowed by whichever is defined later; a staged constant *duplicating* a
    live one with different wording freezes inconsistent stimuli into the dataset.
    Reconcile against the live names first — prefer the canonical one and re-run
    the affected cells.
  - **Insertion outside `PROBES`.** Locating "the last probe on this fixture"
    without bounding the search to the live list can land an entry in
    `RETIRED_PROBES`, where it validates fine and never runs.
"""

from __future__ import annotations

import probes_data as d

STAGING_VERSION = "empty"

STAGING_FIXTURES: dict = {}

STAGING_PROBES: list = []


# --------------------------------------------------------------------------
# Validation — reuses probes_data.validate()
# --------------------------------------------------------------------------

def validate():
    """Validate staged probes under the LIVE validator, then restore.

    Splices the staged fixtures and probes into `probes_data`'s module-level
    collections, calls its `validate()`, and restores in a `finally`. Reusing
    the real function rather than reimplementing it is the point: a staged
    probe clears exactly the bar a live one does — required check keys, control
    firing, `clean_example` passing every mechanical check, family/direction/
    length metadata, fixture-persona agreement — and cannot drift from it.
    """
    saved_fixtures = dict(d.FIXTURES)
    saved_probes = list(d.PROBES)
    try:
        d.FIXTURES.update(STAGING_FIXTURES)
        d.PROBES.extend(STAGING_PROBES)
        d.validate()
    finally:
        d.FIXTURES.clear()
        d.FIXTURES.update(saved_fixtures)
        d.PROBES[:] = saved_probes


def staged_ids():
    return [p["id"] for p in STAGING_PROBES]


def splice_into_live() -> list[str]:
    """Make the staged probes visible to the runners, permanently, in-process.

    Opt-in via `--staged` on `run_probe.py` / `run_matrix.py`, which is how a
    staged probe gets smoke-tested BEFORE it is merged — the order that matters,
    since a prefix defect is far cheaper to find before a run than after.

    Deliberately NOT restored: unlike `validate()`, a runner process exists to
    run these and then exit. It is also idempotent, so `run_matrix` re-splicing
    in each `run_probe` subprocess is harmless.

    Outputs written this way carry the staged `probe_hash`, so when these are
    merged into `PROBES` unchanged the scorer treats those cells as current
    rather than stale — the run is not wasted by the merge.
    """
    d.FIXTURES.update(STAGING_FIXTURES)
    live = {p["id"] for p in d.PROBES}
    added = [p for p in STAGING_PROBES if p["id"] not in live]
    d.PROBES.extend(added)
    return [p["id"] for p in added]


if __name__ == "__main__":
    import sys
    from pathlib import Path

    # Same as probes_data's own __main__: the check engine lives in harness/.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

    validate()
    live = set(d.probe_ids()) | {p["id"] for p in d.RETIRED_PROBES}
    clash = live & set(staged_ids())
    assert not clash, f"staged id collides with a live/retired probe: {sorted(clash)}"
    print(f"staging {STAGING_VERSION}: {len(STAGING_PROBES)} probes OK "
          f"(live dataset {d.DATASET_VERSION} untouched)")
    by_persona: dict[str, int] = {}
    for p in STAGING_PROBES:
        by_persona[p["persona"]] = by_persona.get(p["persona"], 0) + 1
    for persona, n in sorted(by_persona.items()):
        print(f"  {persona:14s} {n}")
    for p in STAGING_PROBES:
        print(f"  {p['id']:24s} {d.probe_hash(p)}  {p['family']}/{p['direction']}")
