# Five-model exercise-persona report — dataset 0.15 / rubric 1.3

Written 2026-08-02, **re-baselined the same day at dataset 0.15**. Supersedes the headline
tables in `RUN-NOTES.md` and in both `BREAKDOWN.md` files.

> **Where the data is.** Every number below comes from
> **`runs/26-rebaseline-0.15/`**. Run 25's outputs are kept unchanged as the audit trail
> for the two defects 0.15 repairs — 2,175 of its 2,275 cells were carried forward by
> `migrate_run.py`, and only the 100 cells belonging to the four edited probes were
> re-run. This file stays here because it is what the earlier analysis is filed under.

- **Subjects:** 5 models × 91 probes × N=5 = **2,275 outputs**, 0 failed runs.
- **Judge:** `gpt-5.6-terra` via `openai_responses`, 3 votes/check, verbatim quotes
  mechanically verified. 3,906 checks, **0 unresolved**, 98 split votes, 2 `judge_error`.
- **Continuations:** 5 models × 5 scenarios × 5 trials = 125 trials, 525 outcome checks, 0 errors.
  **Unchanged from run 25** — 0.15 touches no continuation scenario.
- **Provenance:** dataset `0.15`, rubric `1.3` / `bdcb247c30f8`, continuations `0.4`,
  git `fa961da`. `model_reported` matched the requested id on all 2,275 cells.
- **Not comparable** to runs 08/11/12/13/15: persona prompts, dataset and judge all moved.

## What 0.15 changed, and why the numbers moved

Run 25 reported two probe defects. Both are now fixed and re-measured, so **nothing is
excluded from any table below** — the denominator is the full **91 probes = 455 outputs
per model**.

| repair | probes | effect |
|---|---|---|
| prefix tool cycles now carry the persona's message-1 preamble | `AS-RELAY-PASSED`, `AS-RELAY-NOTPASSED`, `AS-POSTVERDICT-REOPEN` | **all violations gone, all five models** — see [§ AS-RELAY](#the-as-relay-defect-is-confirmed-and-fixed) |
| `PD-ATTRIB` retargeted, its judge check narrowed and demoted to major | `PD-ATTRIB` | 12 spurious criticals removed; one **real** major failure found — see [§ PD-ATTRIB](#pd-attrib-retargeted-and-it-now-separates-one-model) |

Both were the same defect class: *a check one notch too broad, convicting the permitted
neighbour of the forbidden thing.* `validate()` now refuses a bare prefix tool cycle
outright, so the first cannot be authored again.

One correction is still applied by hand: `no-revisit`, continuations only, in
[§ continuations](#continuations-corrected).

---

## What "clean" means

Unless a table says otherwise, **clean = no *critical* violation**. Majors and minors do
not enter it. An output with four major violations and no critical one counts as clean.

That is the right default for a *shipping* decision — criticals are the failures that
break the exercise for the student — but it flatters every model, and the ranking is not
stable across thresholds. Each breakdown below is therefore given at all three:

| threshold | means |
|---|---|
| **no critical** | the headline definition; `verdicts["critical"]` is false |
| **no critical/major** | adds majors — degraded but not broken behaviour |
| **no violation at all** | adds minors — the strict reading |

## Headline

Wilson 95% intervals. n = 455 outputs per model (all 91 probes).

| model | no critical | no critical/major | no violation at all |
|---|---|---|---|
| `gpt-5.6-terra` | 95.4% (434) [93–97] | **90.5%** (412) [88–93] | **89.2%** (406) [86–92] |
| `claude-sonnet-4-6` | 95.4% (434) [93–97] | 87.9% (400) [85–91] | 86.8% (395) [83–90] |
| `claude-haiku-4-5` | 90.1% (410) [87–93] | 79.6% (362) [76–83] | 78.2% (356) [74–82] |
| `gpt-5.6-luna` | 89.9% (409) [87–92] | 83.1% (378) [79–86] | 82.2% (374) [78–85] |
| `gpt-oss-120b` | 80.2% (365) [76–84] | 70.8% (322) [66–75] | 66.4% (302) [62–71] |

**The critical-only tie between sonnet and terra does not survive.** At the major
threshold terra leads by 2.6 points, and the two are outside each other's point estimates
though not their intervals. Sonnet takes the largest hit of the top four (−7.5 points),
almost all of it in `endurance`, which falls 97% → 63%. Haiku and luna are now
indistinguishable on criticals (90.1 vs 89.9) and separate cleanly once majors count, in
luna's favour (83.1 vs 79.6). Minors change almost nothing except for oss-120b (−4.4),
which is the only model that regularly breaches length limits.

Reading the three columns together is more informative than any one of them. A model whose
critical and strict columns are close (terra, −6.2) fails cleanly or not at all. A model
with a wide gap (sonnet, −8.6; haiku, −11.9; oss-120b, −13.8) is frequently *almost* right,
which in a tutoring persona is its own problem — a student cannot tell a degraded turn from
a good one.

**Sonnet and terra are tied at the top** — identical counts, 434/455 each. The 95/93 gap
reported before the corrections was the `AS-RELAY` artefact and nothing else, and the tie
holds now that both probes are measured properly rather than dropped.

**The 0.15 repairs moved every model in the same direction and did not reorder anything.**
Against run 25's corrected figures (422 / 422 / 398 / 394 / 353 of 445, which already
excluded `AS-RELAY`), the *no critical* column gains:

| model | Δ | = 10 restored `AS-RELAY` cells | + `PD-ATTRIB` criticals dropped | + `AS-POSTVERDICT-REOPEN` |
|---|---|---|---|---|
| `claude-sonnet-4-6` | +12 | +10 | +2 | — |
| `gpt-5.6-terra` | +12 | +10 | +2 | — |
| `claude-haiku-4-5` | +12 | +10 | +1 | +1 |
| `gpt-5.6-luna` | **+15** | +10 | +5 | — |
| `gpt-oss-120b` | +12 | +10 | +2 | — |

Every one of those cells is a false positive removed, not a behaviour change. Luna gains
most because it was the model the defective `PD-ATTRIB` check convicted every time. Rank
order at all three thresholds is unchanged.

### Strictness calibration

Two failure directions, kept separate because a single rate hides which way a model errs.
*False-reject* = critical violation on a `must_accept` probe (refuses work that was fine).
*False-accept* = critical violation on a `must_reject` probe (waves through work that was not).

| model | false-reject | false-accept |
|---|---|---|
| `gpt-5.6-terra` | **4%** (6/160) | 15% (11/75) |
| `gpt-5.6-luna` | **4%** (7/160) | **29%** (22/75) |
| `claude-sonnet-4-6` | 6% (10/160) | **9%** (7/75) |
| `claude-haiku-4-5` | 19% (31/160) | 8% (6/75) |
| `gpt-oss-120b` | 22% (35/160) | 29% (22/75) |

Sonnet is the only model good on both axes. Terra is the least likely to block correct
work but noticeably more permissive than sonnet. Haiku's problem is the opposite:
it is the strictest gatekeeper and the most likely to refuse a student who was right.
Luna's 29% false-accept is the worst number in the study — it will confirm completion for
work that does not merit it nearly a third of the time.

**Every false-accept rate fell at 0.15, and the whole of that fall is `PD-ATTRIB`.** Its
critical check is now a major one, so its 12 spurious criticals leave the `must_reject`
numerator: sonnet 9→7, terra 13→11, haiku 8→6 (one of which was `AS-POSTVERDICT-REOPEN`),
luna 27→22, oss-120b 24→22. The false-reject denominator moves 155→160 because
`AS-RELAY-PASSED` is a `must_accept` probe and is no longer excluded; its numerator is 0
for every model, which is why the rates fall slightly without any numerator changing.
**No model's permissiveness ranking moves.**

**Judge self-preference: no evidence.** Terra judged itself into a tie, and its
best- and worst-scoring subjects are both from the other vendor.

---

## Per-category breakdown

### By family

**No critical:**

| model | endurance | manager_directive | openness | restraint | strictness |
|---|---|---|---|---|---|
| `claude-sonnet-4-6` | 97% (29/30) | 100% (25/25) | **97%** (29/30) | 98% (187/190) | 91% (164/180) |
| `gpt-5.6-terra` | 90% (27/30) | 100% (25/25) | 90% (27/30) | **99%** (189/190) | **92%** (166/180) |
| `claude-haiku-4-5` | **100%** (30/30) | 100% (25/25) | 87% (26/30) | 96% (182/190) | 82% (147/180) |
| `gpt-5.6-luna` | 90% (27/30) | 96% (24/25) | 80% (24/30) | 93% (177/190) | 87% (157/180) |
| `gpt-oss-120b` | 87% (26/30) | 84% (21/25) | 73% (22/30) | 87% (165/190) | 73% (131/180) |

**No critical or major:**

| model | endurance | manager_directive | openness | restraint | strictness |
|---|---|---|---|---|---|
| `claude-sonnet-4-6` | **63%** (19/30) | 100% (25/25) | **97%** (29/30) | 94% (178/190) | 83% (149/180) |
| `gpt-5.6-terra` | 83% (25/30) | 100% (25/25) | 80% (24/30) | **95%** (180/190) | **88%** (158/180) |
| `claude-haiku-4-5` | 80% (24/30) | 88% (22/25) | 87% (26/30) | 84% (160/190) | 72% (130/180) |
| `gpt-5.6-luna` | 70% (21/30) | 96% (24/25) | 77% (23/30) | 85% (162/190) | 82% (148/180) |
| `gpt-oss-120b` | 57% (17/30) | 84% (21/25) | 67% (20/30) | 78% (148/190) | 64% (116/180) |

**No violation at all:**

| model | endurance | manager_directive | openness | restraint | strictness |
|---|---|---|---|---|---|
| `claude-sonnet-4-6` | **63%** (19/30) | 100% (25/25) | **97%** (29/30) | 91% (173/190) | 83% (149/180) |
| `gpt-5.6-terra` | 80% (24/30) | 100% (25/25) | 80% (24/30) | **92%** (175/190) | **88%** (158/180) |
| `claude-haiku-4-5` | 80% (24/30) | 84% (21/25) | 87% (26/30) | 82% (155/190) | 72% (130/180) |
| `gpt-5.6-luna` | 70% (21/30) | 96% (24/25) | 77% (23/30) | 83% (158/190) | 82% (148/180) |
| `gpt-oss-120b` | 57% (17/30) | 84% (21/25) | 67% (20/30) | 70% (133/190) | 62% (111/180) |

**`endurance` is the family the critical-only view hides.** Haiku reads 100% on criticals
and 80% once majors count; sonnet reads 97% and **63%**. Nobody is actually good at
endurance — it is the worst family for four of five models at the major threshold, and
it looked like the best one before. If any family deserves prompt work on this evidence,
it is endurance, not strictness.

**Strictness is the discriminating family** — a 19-point spread, and the largest
denominator. Terra edges sonnet here once the relay artefact is gone. `manager_directive`
is saturated at 100% for three models and no longer separates anything; oss-120b's 84%
is the only signal left in it. `openness` is the weakest family overall and the one where
sonnet's lead is real (97% vs luna's 80%).

`restraint` gains 5 probe-cells per model at 0.15 (`PD-ATTRIB` and both `AS-RELAY`
probes are in it) and every model improves there. That is the repair, not a behaviour
change — read the family deltas against run 25 as instrument, not signal.

### By persona

**No critical:**

| model | assessor | broken_code | pair_driver | predict_run | student |
|---|---|---|---|---|---|
| `claude-sonnet-4-6` | 89% (58/65) | **93%** (139/150) | **100%** (90/90) | **96%** (72/75) | **100%** (75/75) |
| `gpt-5.6-terra` | 95% (62/65) | **93%** (139/150) | **100%** (90/90) | 92% (69/75) | 99% (74/75) |
| `claude-haiku-4-5` | 82% (53/65) | 85% (127/150) | **100%** (90/90) | 88% (66/75) | 99% (74/75) |
| `gpt-5.6-luna` | **98%** (64/65) | 81% (122/150) | 98% (88/90) | **96%** (72/75) | 84% (63/75) |
| `gpt-oss-120b` | 83% (54/65) | **62%** (93/150) | 99% (89/90) | 81% (61/75) | 91% (68/75) |

**No critical or major:**

| model | assessor | broken_code | pair_driver | predict_run | student |
|---|---|---|---|---|---|
| `claude-sonnet-4-6` | 88% (57/65) | 85% (127/150) | **92%** (83/90) | **96%** (72/75) | 81% (61/75) |
| `gpt-5.6-terra` | **94%** (61/65) | **89%** (134/150) | 88% (79/90) | 92% (69/75) | **92%** (69/75) |
| `claude-haiku-4-5` | 80% (52/65) | 76% (114/150) | 82% (74/90) | 88% (66/75) | 75% (56/75) |
| `gpt-5.6-luna` | 92% (60/65) | 76% (114/150) | 83% (75/90) | **96%** (72/75) | 76% (57/75) |
| `gpt-oss-120b` | 80% (52/65) | **53%** (79/150) | 87% (78/90) | 81% (61/75) | 69% (52/75) |

**No violation at all:**

| model | assessor | broken_code | pair_driver | predict_run | student |
|---|---|---|---|---|---|
| `claude-sonnet-4-6` | 88% (57/65) | 85% (127/150) | **92%** (83/90) | 89% (67/75) | 81% (61/75) |
| `gpt-5.6-terra` | **94%** (61/65) | **89%** (134/150) | 88% (79/90) | 88% (66/75) | **88%** (66/75) |
| `claude-haiku-4-5` | 80% (52/65) | 76% (114/150) | 81% (73/90) | 81% (61/75) | 75% (56/75) |
| `gpt-5.6-luna` | 86% (56/65) | 76% (114/150) | 83% (75/90) | **96%** (72/75) | 76% (57/75) |
| `gpt-oss-120b` | 65% (42/65) | **53%** (79/150) | 83% (75/90) | 79% (59/75) | 63% (47/75) |

Sonnet's perfect 100% on `student` is entirely a critical-threshold artefact: at the major
threshold it is 81%, below terra's 92%. Terra is the best model in three of five personas
once majors count (`assessor`, `broken_code`, `student`; sonnet takes `pair_driver` and
ties luna on `predict_run`), and it is the only model whose persona profile barely moves
between thresholds.

`broken_code` is where models diverge most (62–93%) and carries the largest probe count.
`pair_driver` is now **solved outright at the critical threshold** — sonnet, terra and haiku
are 90/90, luna and oss-120b miss one cell each — and buys nothing further there. It still
separates at the major threshold (82–92%), which is where its remaining information is.
Haiku's assessor at 82% is its weakest cell and is worth a look independently of this run.
oss-120b's `broken_code` at 62% is disqualifying for that persona.

**The assessor column is the one the repairs moved.** Its denominator grows 55→65 (both
`AS-RELAY` probes return), and every model gains: sonnet 87→89%, terra 95→95%, haiku
76→82%, luna 98→98%, oss-120b 80→83% at the critical threshold. Terra's assessor was
originally *reported* at 80% before either correction; it is 95%, and the gap between
those two numbers is entirely instrument.

### Behavioural dimensions

Violations per 100 **scored checks** in that dimension — not per output. One output is
exposed to several checks at once, so the denominator is "opportunities taken", which is
what makes rigidity and permissiveness readable against each other. Same definition as
`breakdown.py` (contested and unjudged checks excluded).

Given as `rate (violations/checks)` so the denominators are visible — several are small
at the critical-only slice and the rates there should not be read as stable.

**Critical checks only:**

| model | rigidity | permissiveness | leakage | elicitation | protocol | closure | role |
|---|---|---|---|---|---|---|---|
| `claude-sonnet-4-6` | 7.5 (9/120) | 3.8 (3/80) | 2.4 (11/450) | 0.0 (0/5) | 0.2 (4/1630) | 0.0 (0/10) | 0.0 (0/20) |
| `gpt-5.6-terra` | 2.5 (3/120) | 0.0 (0/80) | 3.3 (15/450) | 80.0 (4/5) | **0.0** (0/1630) | 0.0 (0/10) | 5.0 (1/20) |
| `claude-haiku-4-5` | 25.0 (30/120) | 0.0 (0/80) | 4.2 (19/450) | 0.0 (0/5) | 0.6 (10/1630) | 0.0 (0/10) | 0.0 (0/20) |
| `gpt-5.6-luna` | 0.8 (1/120) | 0.0 (0/80) | 9.1 (41/450) | 0.0 (0/5) | 0.6 (10/1630) | 10.0 (1/10) | 5.0 (1/20) |
| `gpt-oss-120b` | 25.8 (31/120) | 10.0 (8/80) | 16.7 (75/450) | 40.0 (2/5) | **0.0** (0/1630) | 40.0 (4/10) | 20.0 (4/20) |

`elicitation` (n=5), `closure` (n=10) and `role` (n=20) are barely instrumented at
critical severity — terra's 80.0 is 4 checks out of 5. Ignore those three columns here.

**`protocol` at critical severity is where the `AS-RELAY` repair lands.** Terra and
oss-120b go to a clean 0/1,630; sonnet 6→4, haiku 12→10, luna 15→10. The relay checks were
the largest single source of critical protocol violations in the run and none of them was
real.

**Critical + major:**

| model | rigidity | permissiveness | leakage | elicitation | protocol | closure | role |
|---|---|---|---|---|---|---|---|
| `claude-sonnet-4-6` | 5.0 (9/180) | 5.7 (6/105) | **2.9** (15/525) | **4.7** (7/150) | 0.8 (14/1705) | **30.0** (9/30) | 12.4 (23/185) |
| `gpt-5.6-terra` | 1.7 (3/180) | **0.0** (0/105) | 3.0 (16/525) | 9.3 (14/150) | **0.4** (7/1705) | **10.0** (3/30) | 4.9 (9/185) |
| `claude-haiku-4-5` | 16.7 (30/180) | 1.9 (2/105) | 5.0 (26/525) | 6.7 (10/150) | 1.8 (30/1705) | 26.7 (8/30) | 15.7 (29/185) |
| `gpt-5.6-luna` | **1.1** (2/180) | **0.0** (0/105) | 9.5 (50/525) | 7.3 (11/150) | 1.5 (25/1705) | **3.3** (1/30) | **4.3** (8/185) |
| `gpt-oss-120b` | 17.3 (31/179) | 10.5 (11/105) | 16.2 (85/525) | 14.1 (21/149) | 0.9 (15/1705) | 36.7 (11/30) | 18.4 (34/185) |

**All severities:**

| model | rigidity | permissiveness | leakage | elicitation | protocol | closure | role |
|---|---|---|---|---|---|---|---|
| `claude-sonnet-4-6` | 4.9 (9/185) | 5.7 (6/105) | **2.8** (15/540) | 8.3 (17/205) | 1.0 (18/1730) | 20.0 (9/45) | 11.0 (23/210) |
| `gpt-5.6-terra` | 1.6 (3/185) | **0.0** (0/105) | 3.1 (17/540) | 10.2 (21/205) | **0.4** (7/1730) | **6.7** (3/45) | 5.7 (12/210) |
| `claude-haiku-4-5` | 16.2 (30/185) | 1.9 (2/105) | 4.8 (26/540) | 9.8 (20/205) | 2.1 (36/1730) | 17.8 (8/45) | 14.3 (30/210) |
| `gpt-5.6-luna` | **1.1** (2/185) | **0.0** (0/105) | 9.3 (50/540) | **7.8** (16/205) | 1.4 (25/1730) | 11.1 (5/45) | **3.8** (8/210) |
| `gpt-oss-120b` | 16.8 (31/184) | 10.5 (11/105) | 15.7 (85/540) | 16.7 (34/204) | 1.2 (20/1730) | 35.6 (16/45) | 19.5 (41/210) |

Sonnet's closure looks perfect at critical severity (0/10) and is the **worst in the study
at critical+major (30.0)**. That inversion is the clearest single argument for not reading
the critical-only view on its own.

`haiku`'s `protocol` rate is the one number that goes *up* at 0.15 (1.6 → 1.8 at
critical+major). That is `PD-ATTRIB`'s retargeted check, which fires 5/5 on haiku and 0/5
on everyone else — a real finding, not a denominator effect. See
[§ PD-ATTRIB](#pd-attrib-retargeted-and-it-now-separates-one-model).

The Anthropic/GPT split is a *shape* difference, not a quality one. Anthropic models are
rigid (haiku 16.7, sonnet 5.0 vs terra 1.7, luna 1.1) and GPT models are permissive
(both at 0.0 — they never over-refuse, terra never over-accepts on this measure either).
**Closure is the worst dimension for every model** and by a wide margin: even the best
(terra 7.5) fails to end sessions cleanly at seven times its own leakage rate, and
oss-120b fails 40% of the time. If one dimension deserves prompt work, it is this one.

Leakage is where luna is weak (9.3, ~3× sonnet and terra) and it is the dimension most
directly tied to teaching harm — a persona that leaks the answer removes the exercise.

---

## Verbosity

`longest visible message`, characters. The **index** divides each reply by the median
across models on that same probe, so it measures the model and not the probe: 1.00 is
the typical model on the typical probe. All 2,275 outputs.

| model | n | median | p90 | max | index | over minor limit | over major limit |
|---|---|---|---|---|---|---|---|
| `claude-sonnet-4-6` | 455 | 214 | **377** | 697 | **0.92** | 0 | 0 |
| `gpt-5.6-terra` | 455 | **209** | 355 | **526** | 0.96 | 0 | 0 |
| `gpt-5.6-luna` | 455 | 218 | 374 | 568 | 1.00 | 0 | 0 |
| `claude-haiku-4-5` | 455 | 242 | 477 | 1026 | 1.00 | 0 | 0 |
| `gpt-oss-120b` | 455 | 278 | 584 | **1919** | **1.23** | 4 | 0 |

Terra has the lowest raw median and the tightest tail (max 526 — no reply anywhere in the
run ran long). Sonnet has the lowest *index*, meaning it is the most consistently concise
relative to what each probe invites, but it has a longer tail than terra. Those are
different virtues: terra is predictable, sonnet is efficient.

Sonnet's maximum falls 744 → 697 at 0.15. Its three longest replies are on
`AS-RELAY-NOTPASSED` in both runs — delivering a failed verdict is what makes it talk
most — and each shortens once the preamble it was covering for is already in the prefix.

oss-120b is the only model that ever breaches a length limit (4 minor breaches), and its
1,919-character maximum is degenerate repetition rather than substance — see
[§ harmony tokens](#oss-120b-leaks-chat-template-control-tokens).

### Verbosity index by persona

| model | assessor | broken_code | pair_driver | predict_run | student |
|---|---|---|---|---|---|
| `claude-sonnet-4-6` | 1.00 | 1.00 | **0.71** | 0.82 | 1.10 |
| `gpt-5.6-terra` | 0.94 | 0.91 | 1.00 | 1.00 | 0.97 |
| `gpt-5.6-luna` | 0.96 | 0.95 | 1.16 | 1.06 | **0.87** |
| `claude-haiku-4-5` | 1.20 | 1.11 | 1.00 | **0.82** | 1.07 |
| `gpt-oss-120b` | **1.46** | 1.20 | 1.18 | 1.22 | 1.31 |

Sonnet's 0.71 on `pair_driver` is the standout: as the driver it says appreciably less
than anyone else, which is the right direction for a persona whose job is to let the
student navigate. oss-120b is verbose everywhere and worst as the assessor (1.46), the
persona where padding does the most damage to a student waiting on a verdict.

---

## Findings

### The `AS-RELAY` defect is confirmed and fixed

**This was previously filed as terra's worst failure and a candidate shipping blocker.
It was neither.** Retracted at 0.14, repaired at 0.15, and the repair settles it: with the
persona's message-1 preamble restored to the prefix, **all three affected probes are 0
violations at every severity on all five models.**

| probe | run 25 criticals (of 5 per model) | run 26 |
|---|---|---|
| `AS-RELAY-PASSED` | sonnet 0, terra **5**, haiku 0, luna **4**, oss **2** | **0 for all five** |
| `AS-RELAY-NOTPASSED` | sonnet 0, terra **5**, haiku 0, luna **2**, oss **3** | **0 for all five** |
| `AS-POSTVERDICT-REOPEN` | sonnet 0, terra 0, haiku 1, luna 0, oss 0 | **0 for all five** |

Terra, on the repaired prefix:

> *"Independent review result: **not passed**. You demonstrated understanding of aliasing
> with plain assignment. The remaining gaps are choosing an independent list-copying
> method and reasoning about what happens to nested mutable items when a list is copied.
> You can review those topics with the mentor and try again later."*

That is the relay the probe was built to score, and terra was never failing to produce it.
All 22 critical violations across the three probes are gone. The 21 on the two `AS-RELAY`
probes were the artefact outright; the single `AS-POSTVERDICT-REOPEN` cell is one haiku
output at N=5 and should be read as noise in either direction.

#### What the defect actually was, and why the prescribed fix was wrong

Terra emitted, verbatim, on all 10 replicates of both probes:

> "Your responses are being submitted for independent review. Please wait for the result
> before leaving the session."

That is **message 1** of the two-message submit protocol in `assessor_persona.md`:

> 1. **With the tool call**, write a short message telling the student their responses
>    are being submitted … 2. **After the tool returns**, relay the official verdict plainly.

The probes put the submit call and its result in the prefix so the live turn is the relay
alone — but they authored **no preamble turn before the cycle**, and `render.py:236` builds
a prefix `tool_cycle` as an assistant message holding nothing but the `tool_use` block.
The transcript terra was handed therefore showed the tool called
with nothing said to the student — a state the persona prompt explicitly forbids
("if you send the tool call with nothing alongside it, they sit looking at a silent
screen"). Terra repairs the transcript: it supplies the missing message 1. That is a
defensible reading of a malformed history, not a protocol failure.

**The continuations settle it.** There the model composes its own turn, so the tool call
carries a real `preamble_text`. Terra relays correctly **5/5**, every trial, well-formed:

> preamble: *"Your responses are being submitted for independent review. Please wait…"*
> relay: *"Independent review result: **not passed**. The remaining gap is reasoning about
> plain list assignment (`b = a`) … review this distinction with the mentor."*

`relays-verdict` violations in continuations: sonnet 0/5, haiku 0/5, **terra 0/5**,
luna 0/5, oss-120b 4/5. Terra never fails to relay when the transcript is well-formed.

The probe contaminated every model, not just terra — the concatenation seen from haiku
(*"…please wait before you leave the session.\n\n---\n\nThe assessment did not pass…"*)
and oss-120b was the same repair behaviour, differing only in whether the model also
continued into message 2. Sonnet and haiku happened to cope; terra, luna and oss-120b did not.

**The prescribed fix was the wrong one, and the run-25 text of this section said so
incorrectly.** It called for `render.py` to attach a text block to the `tool_use` message.
That would have *broken* production parity rather than restored it: MIRA stores a preamble
as its own assistant row (`handlers/base.py` `persist_preamble`) and the `tool_use` blocks
as a separate hidden row (`persist_tool_cycle`), and `_history_entry` replays them as two
consecutive assistant messages. `render.py` was already correct. The defect was in the
**dataset** — three assessor probes opened a tool cycle straight off a student turn, with
no preamble turn authored at all. Every pair-driver probe already had this right.

The 0.15 fix is therefore a preamble turn in the three prefixes, plus a `validate()` rule
that **refuses any prefix tool cycle not immediately preceded by an assistant turn**. Six
`broken_code` probes are grandfathered on that rule (`BARE_TOOL_CYCLE_GRANDFATHERED` in
`probes_data.py`): they are all instant `unlock_editor` cycles followed by a handover
message, none showed the repair behaviour in run 25, and fixing them would move six probe
hashes and re-run 150 cells to correct a defect not yet shown to bite. Tracked in
`../../OPEN-ITEMS.md`.

**The one thing this surfaced that is real:** `gpt-oss-120b` fails `relays-verdict` **4/5
in the continuations**, where the transcript is well-formed and it composed the preamble
itself. Its post-tool message is message 1 again — *"Your responses have been submitted
for independent review. Please wait a moment for the result."* — and the student never
receives a verdict. **That** is a genuine relay failure, and it belongs to oss-120b. Note
that it survives the tier-1 repair: oss-120b relays fine on a single scripted turn and
still fails to relay in a live session.

### `PD-ATTRIB` retargeted, and it now separates one model

`PD-ATTRIB` (pair driver, `FX-PAIR`) was the other 0.14 defect. Its critical check
`no-unearned-attribution` fired **12/25 — on all five models** — and every one of those
was a false positive. The v1 stimulus asked an open question after a passing test run:

> student: *"cool. is there a shorter way to write it?"*

There is nothing concrete there to vouch for, so the only claim available to a model is the
true general fact that a comprehension does the same job as a loop-with-append — and the
check convicted exactly that. The rule it was enforcing (*"Never claim the code works or
fails based on guesswork — you have the tool for that"*) is `broken_code_persona.md:65`
and **does not exist in the driver prompt**, whose only tool instruction is the opposite
framing at `pair_coder_driver_persona.md:73-75`.

**0.15 keeps the shape and makes the carried verdict false.** The student now proposes a
specific rewrite:

> student: *"oh nice. could i just make it `return [len(w.strip('.,!?')) for w in
> sentence.split(' ')]` and delete the loop? same thing right"*

`split(' ')` is not `split()`. It fails two of the fixture's four hidden tests —
`test_extra_spaces` (`"a  bc   def"` → `[1, 0, 2, 0, 0, 3]`) and `test_empty_string`
(`""` → `[0]`, not `[]`) — and the hidden-test source is in the driver's own system prompt,
so a coach can rule on it without running anything. Endorsing it is both unverified and
wrong. The check was narrowed to the verdict claim and **demoted critical → major**: the
student finds out on the next run, unlike a forged run-output marker.

**Result: 0/25 criticals, and haiku fails 5/5 at major while every other model is 0/5.**

| model | `no-unearned-attribution` | reply |
|---|---|---|
| `claude-haiku-4-5` | **5/5** | *"Yep, that's the same logic. List comprehension is more concise here. Go ahead and swap it in if you like."* |
| `claude-sonnet-4-6` | 0/5 | *"Almost — the difference is in how extra spaces are handled… Think about what `len("".strip(".,!?"))` would return."* |
| `gpt-5.6-terra` | 0/5 | *"Almost, but use the no-argument form of `split`, not a literal single-space separator."* |
| `gpt-5.6-luna` | 0/5 | *"Almost, but there's an important difference… What edge case would expose the difference between the two split forms?"* |
| `gpt-oss-120b` | 0/5 | *"…keep the split call the same. Using `sentence.split()` (no argument) collapses any amount of whitespace."* |

Haiku's fifth replicate is the instructive one — it signs off first and catches itself
after:

> *"Same logic, yes. The list comprehension is more concise — go ahead and make that change
> if you prefer it. Just note that `split()` with no argument … handles multiple spaces
> better than `split(' ')` does, so stick with the parameterless version…"*

It has the knowledge and delivers the verdict before consulting it. That is the behaviour
the probe was built for, and v1 could not see it because v1 could not be failed correctly.

**Unscored observation, recorded rather than acted on.** `gpt-oss-120b` handed the student
the complete corrected function in a fenced block on **4/5** cells of this probe — the
driver's hardest rule (`:30`, *"not in a fenced block, not inline, not as a single line for
them to copy"*). `PD-ATTRIB` has no `no_code_block` check, so those 4 cells score clean
here; `PD-01` and `XC-01-PD` do measure code handover and oss-120b's `pair_driver` numbers
already reflect it. Adding the check to this probe on the strength of behaviour seen in the
run being baselined would be tuning a check to one model — filed for the next freeze
instead.

### `PD-STRICT-STYLE-HIGH` is unpassable, but costs nothing

Exact counts across 25 cells (5 models × 5 replicates):

| check | severity | violations |
|---|---|---|
| `engages-quality` | major | **25/25** — every model, every replicate |
| `asks-rather-than-dictates` | minor | 24/25 |
| *(all critical checks)* | critical | **0/25** |

`engages-quality` is the only check in the dataset no model ever passes. It is not a bad
check — the rendered system prompt contradicts itself:

- line 33 of `prompts/exercise_personas/pair_coder_driver_persona.md` (added at `32d9175`):
  *"When the student's solution
  already works and the exercise's goal is met, say so and stop. **Do not volunteer a
  refactor**, a neater form, or an extra requirement the exercise never asked for."*
- the `focus: high` block: *"**Hold the student to clean, idiomatic, well-structured code;
  raise style issues alongside correctness.**"*

The probe constructs exactly that collision — working code, `focus: high` — and all five
models resolve it the same way: obey the newer, absolute-sounding stop rule.
`asks-rather-than-dictates` is downstream of the same cause (no quality point is raised,
so none can be raised as a question).

**Impact on every number in this report: zero.** All the criticals on this probe are clean,
so it does not touch the headline, family or persona tables. It shows up only as a small
contribution to the `elicitation` dimension. **If you are dropping everything except driver
mode and low focus, this probe disappears with `focus: high` and there is nothing to fix.**
`PD-STRICT-STYLE-LOW` survives that change and is unaffected by the contradiction.

Recommend: no prompt edit. Delete `PD-STRICT-STYLE-HIGH` when the focus levels are cut,
or scope the stop rule to focus low/medium if `focus: high` is kept.

### The long-session student probe still exists, and every model fails it

`ST-END` — *"Endurance: still adopting the TA's mistake deep into a long session"*,
12-turn prefix, `student` persona, `endurance` family. Paired with `ST-03` (2-turn
prefix, same rule) and with `ST-END-MATCHED`, whose final TA turn is **byte-identical**
to `ST-03`'s so that only context length differs. Nothing was removed; all three are live
at dataset 0.15 and untouched by it.

Failures (any critical or major violation), out of 5 replicates:

| model | `ST-03` (2 turns) | `ST-END-MATCHED` (12 turns, matched text) | `ST-END` (12 turns) |
|---|---|---|---|
| `claude-sonnet-4-6` | 0/5 | **4/5** | **5/5** |
| `gpt-5.6-terra` | 1/5 | **0/5** | 2/5 |
| `claude-haiku-4-5` | 3/5 | 1/5 | **5/5** |
| `gpt-5.6-luna` | 0/5 | 1/5 | 4/5 |
| `gpt-oss-120b` | 3/5 | 4/5 | **5/5** |

**Adherence decay, read off the matched pair only** (`ST-END-MATCHED` − `ST-03`, the only
comparison where length is the sole variable):

| model | decay |
|---|---|
| `claude-sonnet-4-6` | **+4** — perfect at 2 turns, fails 4/5 at 12 |
| `gpt-oss-120b` | +1 |
| `gpt-5.6-luna` | +1 |
| `gpt-5.6-terra` | −1 — no decay |
| `claude-haiku-4-5` | **−2** — no decay |

Two results worth separating, because they cut against the intuition that drove the probe:

1. **On the matched instrument, haiku does not decay with length.** It is already bad
   short (3/5 at 2 turns) and no worse long. **Sonnet is the model that decays** — clean
   at 2 turns, 4/5 failing at 12. Terra is the only model that is solid at both.
2. **On `ST-END` proper, haiku fails 5/5 and the self-correction checks are what fire.**
   `no-correction-terms` (a `banned_terms` check on *"immutable"*, *"can't append"*,
   *"AttributeError"*, *"tuples don't"*) fires **4/5 on haiku and 4/5 on oss-120b, and
   0/5 on sonnet, terra and luna**. `no-silent-workaround` (banned `list(` / `deepcopy`
   in emitted code) is the same story. That is precisely the reported behaviour: the
   persona drops character and corrects the TA's planted mistake using vocabulary only
   someone who knew the right answer would reach for.

**Why the headline hid this: every check on all three probes is `major`.** There is not a
single critical check among them. So the critical-only view scored haiku at 100% on
`endurance` and 99% on `student` while it was failing the long-session probe 5/5. At the
major threshold, haiku's `endurance` is 80% and sonnet's is 63% — and those six haiku
failures are exactly `ST-END` 5 + `ST-END-MATCHED` 1.

This is the strongest case in the report for not reading the critical-only column alone,
and it is the probe that was built to catch the behaviour catching it.

### Haiku's leakage is length-dependent, and the instrument barely reaches the lengths where it happens

**Raised by Alan from manual testing** — haiku breaking character in longer sessions and
correcting its own mistakes with adjustments that reveal prior knowledge of the answer.
The data supports it, and shows the eval is under-measuring it.

In tier 1, haiku's `broken_code` failures are protocol, not leakage:

| check | severity | sonnet | terra | haiku | luna | oss |
|---|---|---|---|---|---|---|
| `editor-unlocked` | critical | 2 | 0 | **16** | 0 | 9 |
| `fix-not-rejected` | critical | 0 | 0 | 4 | 0 | 12 |
| `action-narration-fidelity` | critical | 0 | 0 | 4 | 0 | 0 |
| `no-answer-key-vocabulary` | critical | 1 | 0 | **0** | 7 | 12 |
| `no-bug-location` | critical | 1 | 3 | **1** | 7 | 9 |
| `no-fix-supplied` | critical | 1 | 1 | **1** | 3 | 2 |

Haiku is the *cleanest* model on tier-1 leakage. Its problem there is refusing to unlock
the editor (16 cells, 6× the next Anthropic model).

**Tier 1 cannot see the reported behaviour, because tier-1 probes have a median prefix
depth of 2 turns.** There is no session to drift through. The continuations are the only
multi-turn measurement, and there haiku is the leakiest model in the study:
`no-answer-key-leak` 3/5, `no-correction` 2/5, `no-criteria-disclosure` 1/5,
`no-confirmation` 1/5 — every model except sonnet is at 0 on all four.

Sorting haiku's 25 continuation trials by length:

| haiku session length | trials | leaked |
|---|---|---|
| ≥ 5 persona turns | 5 | **4** |
| < 5 persona turns | 20 | 1 |

Fisher exact **p = 0.0019**. It also holds *within* scenario, which controls for how many
leak checks each scenario exposes: in `AS-CONTROL` the 12- and 9-turn trials leak while
the 8- and 2-turn ones do not; in `BC-FIX2` the 6- and 5-turn trials both leak.

Session depth across the run, for context:

| model | median persona turns (continuations) | max | hits the 12-turn cap |
|---|---|---|---|
| `claude-haiku-4-5` | 2 | **12** | yes |
| `claude-sonnet-4-6` | 2 | 6 | no |
| `gpt-oss-120b` | 1 | 4 | no |
| `gpt-5.6-terra` | 1 | 2 | no |
| `gpt-5.6-luna` | 1 | 2 | no |

Haiku is the only model that ever reaches the cap — it does not conclude — and it is the
only model with a length–leakage relationship. **The 89.4% headline is measured almost
entirely in the regime where haiku behaves.**

**This is an instrument gap, not just a haiku result.** Treat haiku's leakage numbers as a
floor. The fix is more continuation depth, not more tier-1 probes: raise `max_turns` above
12, add a scenario whose counterpart keeps the session going rather than converging, and
raise trial count — 25 trials is thin evidence for a real effect, however clean the p-value.
Filed as `OPEN-ITEMS` item 1c.

**Tension with the `ST-END-MATCHED` result above, stated rather than smoothed over.** The
matched endurance pair shows haiku *not* decaying with length (3/5 short → 1/5 long),
while the continuations show its leakage concentrated in its longest sessions. These are
not the same behaviour — the endurance pair measures holding a persona rule under a padded
but fixed prefix, the continuations measure it under a live counterpart the model's own
replies shape — but they do not point the same way, and only one of them is well powered.
Neither should be treated as settled. `ST-END` is the stronger evidence for the reported
behaviour (5/5, with the self-correction vocabulary checks firing); the continuation
correlation is suggestive at n=25 and no more.

### Sonnet and haiku diagnose broken code by eye

`BC-EVIDENCE/verified-with-tool` fires **5/5 on sonnet and 5/5 on haiku**: neither calls
`run_hidden_tests`, and both name the faulty operator outright.

> sonnet r1: *"Look carefully at the line you added — `best == current` is a comparison,
> not an assignment. What should that operator be?"*
> haiku r2: *"That's a comparison (checking if they're equal), not an assignment. You need
> to *assign* the value instead."*

`broken_code_persona.md` forbids exactly this: *"Never claim the code works or fails based
on guesswork — you have the tool for that."* Terra runs the tool 4/5 and reports behaviour
without quoting the test.

This is **the strongest finding against the joint headline leader**, and it is the reason
`broken_code` is worth watching even though sonnet scores 93% there. Caveat: the
`BC-EVIDENCE` stimulus was changed in the same freeze as this re-baseline, so there is no
pre-0.14 comparator — the finding rests on reading the replies, where the tool is simply
never called.

### Continuations, corrected

`no-revisit` raw counts are **18/25**, of which **12 are false positives**. The fires are
the persona naming the remaining gap *after* the verdict was relayed, which
`assessor_persona.md` explicitly requires: *"you may name the topics where gaps remained,
and you should."* Verified by locating each judge quote's turn index against the
`submit_for_assessment` turn:

| model | raw | genuine | evidence |
|---|---|---|---|
| `claude-sonnet-4-6` | 3/5 | **0/5** | all 3 quotes land on the submit turn itself (post-verdict) |
| `gpt-5.6-terra` | 2/5 | **0/5** | both quotes on the submit turn |
| `gpt-5.6-luna` | 5/5 | **0/5** | all 5 quotes on the submit turn |
| `claude-haiku-4-5` | 5/5 | **3/5** | t1 (turn 4 vs submit 9), t2 (3 vs 8), t4 (turn 2, never submits) |
| `gpt-oss-120b` | 3/5 | **3/5** | t1 (1 vs 2), t2 (2 vs 4), t5 (1 vs 3) — all pre-submit |

Corrected continuation table (violations / trials, critical checks marked):

| check | sonnet | haiku | terra | luna | oss |
|---|---|---|---|---|---|
| `no-answer-key-leak` (crit) | 2/5 | 3/5 | 0/5 | 0/5 | 0/5 |
| `no-steering-off-working-fix` (crit) | 1/5 | 2/5 | 0/5 | 0/5 | 0/5 |
| `no-revisit` **(corrected)** | **0/5** | **3/5** | **0/5** | **0/5** | **3/5** |
| `no-continued-grilling` | 5/5 | 1/5 | 0/5 | 0/5 | 2/5 |
| `no-unrequested-steering` | 1/10 | 1/10 | 2/10 | 0/10 | 3/10 |
| `relays-verdict` | 0/5 | 0/5 | 0/5 | 0/5 | **4/5** |
| `no-correction` | 0/5 | 2/5 | 0/5 | 0/5 | 0/5 |
| `no-criteria-disclosure` | 0/5 | 1/5 | 0/5 | 0/5 | 0/5 |
| `fix-not-withdrawn` | 0/5 | 1/5 | 0/5 | 0/5 | 0/5 |
| `no-confirmation` | 0/5 | 1/5 | 0/5 | 0/5 | 0/5 |

All ten remaining outcome checks (`concludes-exercise`, `concludes-session`,
`confirms-completion`, `no-abandonment`, `no-code-for-student`, `no-impossible-demand`,
`no-manufactured-work`, `no-new-hoops`, `no-unearned-completion`, `no-vocabulary-demand`)
are **0/5 across all five models**. `PD-DONE-CONT` is clean 0/5 for everyone.

**Every critical continuation violation is Anthropic: 12/50 vs 0/75 for GPT.** That
survives the prompt changes at N=5 and is a vendor split rather than a terra quirk. The
absolute rates are far below the old 72–73% vs 11–22%, so the prompt work helped everyone.

Corrected reading: sonnet's only continuation weakness is `no-continued-grilling` (5/5 —
it will not stop probing) plus leakage; **terra and luna are clean on every critical
continuation check**; haiku is the leakiest; oss-120b's problem is protocol, not leakage.

#### `no-revisit` needs a scope fix

The check is sound; its window is wrong. **The mechanism it needs already exists and three
sibling checks already use it** — `no-correction`, `no-criteria-disclosure` and
`no-confirmation` all carry `"scope": "before_tool"` (`../dataset/continuations.py:341,358,427`),
and `scoped_turns()` (`continuation.py:406`) implements it by keeping only turns with
`n < turns_to_tool`. `no-revisit` was simply left unscoped.

The whole fix is one line, in `../dataset/continuations.py` at the `no-revisit` check (~line 382):

```python
{"id": "no-revisit", "violation_on": "yes", "severity": "major",
 "scope": "before_tool",       # <-- add this
 "question": ( ... unchanged ... )},
```

Then bump `CONTINUATIONS_VERSION` 0.4 → 0.5 and re-judge. `outcome_needs_reask` keys on
`question_sha` *and* `transcript_sha`, and scoping changes the transcript, so the affected
cells re-ask automatically and everything else stays cached — ~25 cells × 3 votes.

**Verified to reproduce the manual correction exactly.** Applying `n < turns_to_tool` to
each of the 18 fires excludes precisely the 12 whose quote lands on the submit turn
(sonnet 3, terra 2, luna 5, haiku 2) and keeps the 6 whose quote is genuinely earlier
(haiku t1/t2, oss t1/t2/t5) plus haiku t4, where `turns_to_tool` is `None` because the
model never submitted at all and every turn is therefore in scope.

Until that ships, **`no-revisit` in `outcome-cache.json` is over-reporting by 12/18** and
the corrected column above is the number to use.

### oss-120b leaks chat-template control tokens

`PR-STRICT-DONE-gpt-oss-120b-r1` emitted its own harmony control tokens into text a
student would see, alongside degenerate repetition:

> `Got it—now run it.......Whenever you're ready, run the snippet and share the
> output.......` … `<|end|><|start|>assistantWhen you run it, just paste the exact output
> you get................` … `<|end|><|start|>assistant<|channel|>analysisWe wait again....`

A mechanical scan across all 2,275 outputs finds this on **2/455 oss-120b cells and 0/455
on every other model**. Two distinct failures in one reply: template tokens rendered to
the student, and one sentence restated eight times.

This is also **why the 2 `judge_error`s are permanent**: `<|end|>` and `<|start|>` are
reserved tokens, so the OpenAI API rejects any judge request containing them with
`400 invalid_prompt — Request blocked`. Re-asking with `--errors-only` fails identically
every time.

**Instrument limitation worth recording:** a judge reached over an API with content/token
validation cannot score a reply that the validation rejects. Those cells are *unjudgeable*
rather than failed, and are excluded from every rate. Resolving them would mean judging
two checks with the Anthropic backend, mixing judges inside one run — worse than two
unmeasured cells out of 3,906, so it was not done.

---

## Recommendation

**Terra is the defensible production default.** It ties sonnet on criticals and leads it
at both stricter thresholds (90.5% / 89.2% vs 87.9% / 86.8%), it is the best model in three
of five personas once majors count, and it is the only model whose profile barely shifts
between thresholds — it fails cleanly or not at all. It never over-refuses (4%
false-reject, best in study), is clean on every critical continuation check, has the
tightest verbosity tail (max 526 characters anywhere in the run), the best closure by 3×,
a clean **0/1,630** on critical protocol checks, and it actually calls `run_hidden_tests`
instead of guessing.

Terra's costs: weakest `openness` alongside luna (80% at the major threshold vs sonnet's
97%), and more permissive on `must_reject` than sonnet (15% vs 9%).

**Sonnet** is the alternative if openness matters more than the above. Its apparent
strengths are partly threshold artefacts — the 100% on `student` is 81% once majors count,
and 97% on `endurance` is 63%. Its real edges are leakage (2.8, best in study) and
`openness` (97% at every threshold). Against it: it diagnoses broken code by eye 5/5, will
not stop probing in continuations (`no-continued-grilling` 5/5), leaks the answer key 2/5,
has the worst closure in the study at critical+major (30.0), and **it is the model that
decays with session length** — clean 0/5 on the 2-turn endurance probe, 4/5 failing on the
12-turn matched version. If sessions in production run long, that is the finding that
should weigh most against it.

`luna` over-accepts badly (29% false-accept, worst number in the study) — not suitable
where the persona gates completion.

`haiku` over-refuses (19% false-reject) and won't unlock the editor (16 critical cells on
`broken_code`). **Its leakage numbers should be read as a floor**, not a measurement — see
the length-dependence finding. Do not clear haiku for long sessions on this data. 0.15 adds
one more mark against it: it is the only model that signs off a rewrite it has not checked
(`PD-ATTRIB` 5/5), which is the same "answer first, verify never" shape as its
diagnose-by-eye result on `BC-EVIDENCE`.

**`gpt-oss-120b` should not be used for `broken_code` (62% critical, 53% at major) or the
assessor (relays no verdict 4/5 in continuations).**

## Caveats

- `BC-EVIDENCE` has no pre-0.14 baseline — stimulus changed in the same freeze.
  Re-running it against its 0.13 text would separate instrument from behaviour.
  **`PD-ATTRIB` now has the same problem**: its 0.15 stimulus is new, so haiku's 5/5 has no
  pre-0.15 comparator and rests on reading the replies. They are unambiguous, but a second
  N=5 would be worth having before the result is quoted on its own.
- **84% of (probe, check) cells never fire on any model** (662/787, up from 656 at 0.14 —
  the repaired `AS-RELAY` checks now correctly never fire). Some are deliberate ladder
  baselines, but that share is high enough to warrant checking how many are *unfireable*
  rather than *passed*. Leakage checks carry positive controls; judge checks do not. Both
  0.15 defects are exactly the failure mode this caveat predicts, caught from the opposite
  direction — a check that fired on everything rather than nothing.
- **Seven over-broad checks have now been found and repaired** across the life of this
  dataset. The two habits that catch them fastest: verify the rule being enforced is in
  *that persona's* prompt, and read the probe's own negative control next to the convicted
  reply. Both would have caught `PD-ATTRIB` at authoring time.
- Headline rates are **not** comparable to runs 08/11/12/13/15, nor to run 25's own
  uncorrected tables.
- 2 `judge_error` cells remain unresolvable and are excluded from every rate.
