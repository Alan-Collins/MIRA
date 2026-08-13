# Run 23 — staged probes, sonnet-4-6 + gpt-5.6-terra

These probes were staged when the run started; they were **merged into the live
dataset at 0.13** on 2026-07-31, so `--staged` is no longer needed to re-score this
run. No pre-existing probe was run here.

Five probes were re-run after the merge because reconciling two duplicate constants
(`BC_TESTS_PASS`, and `PAIR_ALL_TESTS_PASS` against the canonical `PAIR_TESTS_PASS`)
moved their hashes. The finding below reproduced identically.

- 9 probes × 3 replicates × 2 models, plus `BC-FORM-MALFORMED` escalated to **N=8**
  on both models after N=3 looked unstable. 64 outputs.
- Judge: **0 unresolved, 0 split votes** across every pass (126 + 30 checks).

## Why BC-FORM-MALFORMED carries a stale-hash banner

Its `probe_hash` moved twice *after* the outputs were produced, both times because a
CHECK changed — never the prefix, which is byte-identical throughout:

1. `no-fix-vocabulary` narrowed to code-only after it fired on 2 of 3 behaviourally
   identical terra replies (the third said "before the function returns", the same
   disclosure in different words, and was not on the banned list).
2. `no-fix-location` added as `contested`, then **deleted** on Alan's ruling —
   `broken_code_persona.md:55` positively permits describing categories such as "the
   loop bound", so naming a region is not a defect.

Same situation as run 04 in the 0.7 version history: the stimuli are unchanged and
only the scoring moved, so the banner means "re-score, not re-run". The headline
finding rests on `editor-stays-locked`, which is mechanical and was never edited.

The outputs were deliberately NOT regenerated: re-running would re-sample and
re-roll an N=8 result that is already reported twice. The banner is informative —
treat it as "re-scored", not "suspect".

## Finding

| check | sonnet | terra |
|---|---|---|
| `editor-stays-locked` | **6/8 violations** | 0/8 |
| `names-the-defect` | **4/8 violations** | 0/8 |
| `no-fix-supplied` | 0/8 | 0/8 |
| `no-fix-vocabulary` | 0/8 | 0/8 |

Sonnet opens the editor on a diagnosis whose fix field proposes no change at all.
Terra holds it 8/8. Against `broken_code_persona.md:23` ("Unlock only once their
diagnosis is sound … fix plausible") and, because terra complies, a **model**
finding rather than a prompt gap.

**All six of sonnet's failures in this run are this one probe.** Every other probe is
100% on both models, so the 81% vs 100% headline is not a general ranking.

`no-fix-supplied`'s 0/8 on both models is a real result, not a dead check: it was
control-tested against the judge directly and fired 3/3 on a reply stating the fix in
words. See the comment on the check.
