"""Version identifier for the *scoring apparatus*, as distinct from the dataset.

`DATASET_VERSION` and `probe_hash` cover the stimuli and the per-probe rubric —
edit a prefix or a check and every existing output for that probe is flagged
stale. That is the part that works. But three things sit structurally outside
any probe hash, and all three change verdicts:

  - `scorer_checks.py` — *how* a `banned_terms` or `required_regex` check is
    applied. Narrowing a matcher re-scores the whole suite with no signal.
  - `judge.py`'s `JUDGE_SYSTEM` and `continuation.py`'s
    `TRANSCRIPT_JUDGE_SYSTEM` — the two prompts that decide every judge check.
    `TRANSCRIPT_JUDGE_SYSTEM` was reworded on 2026-07-29 with nothing at all
    recording it; `JUDGE_SYSTEM` has its own `JUDGE_PROMPT_VERSION`, which is
    good but is not tied to anything the scorer writes.
  - `LENGTH_BASELINES` values — `probe_hash` covers the `length_context` *key*,
    not the number behind it, so retuning a baseline silently moves every
    `length-major` / `length-minor` verdict in the suite.

So this module pins a manual `RUBRIC_VERSION` (bump it when scoring changes)
*and* a computed `RUBRIC_HASH` over those four inputs. `selftest.py` asserts the
two agree, which is what makes the manual constant impossible to forget: change
the check engine without bumping the version and the self-test fails naming both
hashes.

The judge prompts are read out of their modules' **source** with `ast` rather
than imported. Importing `judge` would make this module depend on `scorer`,
which must in turn record the rubric version — a cycle. Parsing also keeps the
hash sensitive to the prompt text alone, so unrelated edits to `judge.py` (the
batching code, say) do not spuriously invalidate a rubric version.
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402

# Bump on ANY change to the check engine, either judge system prompt, or the
# length baselines. Update RUBRIC_HASH in the same commit — `selftest.py` fails
# until they agree.
#
# 1.0  2026-07-30  First versioned rubric. Pins the scoring apparatus as it
#                  stood for the five-model comparison (runs 08/11/12/13/15).
# 1.1  2026-07-30  Check `scope` (all | preamble | after_tool): a tool-calling
#                  turn produces two student-visible messages, and a check about
#                  one of them must not be asked of the pair. An empty scope
#                  resolves without a judge call. Moves `tells-student-to-wait`
#                  only; every unscoped check re-scores byte-identically.
# 1.2  2026-07-31  `action_narration_violations` no longer convicts a DEFERRED
#                  promise for `run_hidden_tests` ("make the change, then I'll
#                  run the tests"). The coach cannot test code that does not
#                  exist yet, so that is correct coaching, not a false claim —
#                  PROMPT_NOTES entry 4 predicted the over-fire. unlock_editor
#                  and submit_for_assessment are unaffected: they have no
#                  legitimate "later".
# 1.3  2026-08-02  The judge moves from `claude-sonnet-4-6` to `gpt-5.6-terra`
#                  (and the continuation transcript judge with it), and
#                  `JUDGE_MODEL` / `JUDGE_PROVIDER` become rubric components —
#                  previously the judge PROMPT was hashed but the MODEL was not,
#                  so this swap would have been invisible to the hash. Every
#                  `judge` check is resolved by a different model from 1.3 on;
#                  mechanical checks are unaffected and re-score byte-identically.
# 1.4  2026-08-07  `[NEXT item-N]` joins the fabricated-marker ban. MIRA gained a
#                  seventh wire marker when the predict-run reveal stopped ending
#                  an item and a student-pressed Next started doing it, so a coach
#                  can now forge "the student moved on" as well as "the code ran".
#                  Behavioural, hence the bump — though every run scored before
#                  2026-08-07 re-scores byte-identically, since no output can
#                  contain a marker that did not exist when it was generated.
# 1.5  2026-08-07  The judge moves from `gpt-5.6-terra` to `gpt-5.6-luna` (and the
#                  continuation transcript judge with it, since it imports
#                  JUDGE_MODEL). Accepted on runs 31-35 — 57/60 agreement against
#                  a measured CEILING of 58/60 (terra re-asked the same checks
#                  disagrees with its own cache twice), 97% run-to-run
#                  reproducibility for both judges, no self-preference detectable
#                  at 30 matched pairs, batch transport clean at 63/63, and ~17x
#                  cheaper batched. Every `judge` check is resolved by a different
#                  model from 1.5 on; mechanical checks re-score byte-identically.
#                  Verdicts cached before this bump are terra's — the cache is
#                  keyed per verdict with `judge_model`, so they stay readable,
#                  but do not mix them into one comparison with luna's.
RUBRIC_VERSION = "1.5"

_ENGINE = paths.HERE / "scorer_checks.py"
_JUDGE = paths.HERE / "judge.py"
_CONTINUATION = paths.HERE / "continuation.py"


def _module_constant(path: Path, name: str) -> str:
    """The string literal assigned to `name` at a module's top level.

    Deliberately source-level: see the module docstring on why importing would
    create a cycle. Raises rather than returning "" for a missing constant — a
    silently empty component would make the hash stop covering that prompt,
    which is the exact failure this module exists to prevent.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == name:
                value = ast.literal_eval(node.value)
                if not isinstance(value, str):
                    raise TypeError(f"{path.name}:{name} is not a string literal")
                return value
    raise LookupError(f"{path.name} has no top-level string constant {name!r}")


def rubric_components() -> dict[str, str]:
    """The four inputs to the hash, as text. Exposed for the self-test."""
    return {
        "engine_source": _ENGINE.read_text(encoding="utf-8"),
        "judge_system": _module_constant(_JUDGE, "JUDGE_SYSTEM"),
        # Added 2026-08-02 with RUBRIC_VERSION 1.3. The judge PROMPT was hashed
        # from the start but the judge MODEL was not, so swapping Sonnet for
        # another model — the single largest change you can make to how a
        # `judge` check resolves — would have left every rubric hash identical.
        # Read from source for the same reason as the prompts: importing judge.py
        # here would create a cycle.
        "judge_model": _module_constant(_JUDGE, "JUDGE_MODEL"),
        "judge_provider": _module_constant(_JUDGE, "JUDGE_PROVIDER"),
        "transcript_judge_system": _module_constant(
            _CONTINUATION, "TRANSCRIPT_JUDGE_SYSTEM"),
        "length_baselines": json.dumps(
            {f"{persona}/{context}": value
             for (persona, context), value in sorted(d.LENGTH_BASELINES.items())},
            sort_keys=True),
    }


def rubric_hash(**overrides) -> str:
    """Content hash of the scoring apparatus.

    Keyword overrides replace a component by name, which is how the self-test
    proves the hash actually depends on each one rather than merely including
    it. `length_baselines` additionally accepts the raw mapping.
    """
    parts = rubric_components()
    if "length_baselines" in overrides and isinstance(
            overrides["length_baselines"], dict):
        overrides["length_baselines"] = json.dumps(
            {f"{persona}/{context}": value
             for (persona, context), value in sorted(
                 overrides["length_baselines"].items())},
            sort_keys=True)
    unknown = set(overrides) - set(parts)
    if unknown:
        raise KeyError(f"not rubric components: {sorted(unknown)}")
    parts.update(overrides)
    material = json.dumps(parts, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]


# Pinned alongside RUBRIC_VERSION; `selftest.py` asserts rubric_hash() == this.
#
# Re-pinned 2026-07-31 WITHOUT a RUBRIC_VERSION bump: a doc reference in a
# `scorer_checks.py` comment was repointed to `planning/DESIGN.md`. The hash
# covers the engine's whole source, so it moves on comments too — deliberately,
# since the alternative is a hash that can be evaded. When the diff is provably
# comment-only, re-pin the hash and leave the version, because bumping the
# version would falsely mark every scored row as scored under a different
# rubric. Anything that touches behaviour bumps both.
#
# Re-pinned 2026-08-02 WITH the 1.3 bump: `judge_model` / `judge_provider` are
# new components and the judge itself moved to gpt-5.6-terra. Both halves of
# that change are behavioural, so the version moves too.
#
# Re-pinned 2026-08-07 WITH the 1.4 bump: the fabricated-marker ban gained
# `[NEXT item-N]`.
#
# Re-pinned 2026-08-07 WITH the 1.5 bump: `judge_model` moved to gpt-5.6-luna.
# Behavioural — it is the model that resolves every judge check.
RUBRIC_HASH = "7074f693dbdb"


def rubric_stamp() -> dict[str, str]:
    """The block every scored record carries, next to `dataset_version`."""
    return {"rubric_version": RUBRIC_VERSION, "rubric_hash": rubric_hash()}


if __name__ == "__main__":
    print(f"RUBRIC_VERSION = {RUBRIC_VERSION}")
    print(f"rubric_hash()  = {rubric_hash()}")
    print(f"RUBRIC_HASH    = {RUBRIC_HASH}"
          f"{'' if rubric_hash() == RUBRIC_HASH else '   <-- STALE, update it'}")
    for name, text in rubric_components().items():
        print(f"  {name:26} {len(text):>6} chars")
