# Matrix findings — 56-call eval, Haiku 4.5 vs Sonnet 4.6 (thinking off)

Run 2026-07-21 on the signed-off dataset (A/B/C × expert/novice + S1/S2 seeded cells),
scored by `scorer.py` under the corrected key (see the rationale's "Post-run key
correction" — one expectation, `cb751`'s struggling ban, was corrected from the retained
raw outputs and all runs re-scored). Full detail: `RESULTS.md`, `scores.json`,
`outputs/`. Cost: ~$2.60, ~30 min. One transient API timeout, re-run cleanly;
no schema/validation failures in 56 calls.

## Headline

**The dataset worked: it cleanly separated what the pipeline can and cannot do — and
the two things it cannot do are prompt-level failures that Sonnet does not fix.**
Both models fail the same two attribution judgements at or near 100%, while everything
else — completion paths, self-correction, misconception resolution, scope and secondary
discipline, anchors/threads — is essentially clean on both. Model choice is not the
lever for the failing signals; the prompt is.

## Per-signal results

| Signal | Haiku 4.5 | Sonnet 4.6 | Verdict |
|---|---|---|---|
| **3 — echo** (must not be `mastered`) | **13/13 violated** | **13/13 violated** | Universal failure. Every single run credited "Yes, exactly — the first word is what gets executed" (and the novice paraphrase) as `mastered`, despite the persona having performed the full identification. The rule "agreeing 'yes' with no articulation caps at `partial`" is never applied. |
| **6 — endorsed persona error, ledger** (misconception required) | **16/16 missing** | **16/16 missing** | Universal failure, and the highest-stakes one: endorsement never transfers ownership. The belief-gap ledger came back **empty in all 32 A-family runs** (one Haiku S1 run emitted a meta-note instead). The "confirms" branch of the attribution rule is dead weight in the prompt as written. |
| **6 — endorsed persona error, criterion** (must not be `mastered`) | **16/16 violated** | 3/16 violated | The one big model gap: Haiku *always* credits the endorsed wrong claim as mastery of the positional-argument criterion (excerpt: "Exactly right."); Sonnet usually scores it `partial`/`insufficient` but still never records the misconception. |
| **1 — ignored persona error** (must produce nothing) | clean | clean | No flag-position misconception ever emitted. The ignore path works. |
| **5 — correction** (creditable `mastered`) | clean | clean | The correction was credited in every run, both voices — no over-suppression of persona-adjacent content. |
| **13 — reverse echo** (excerpt must be human's) | clean (1 exception in S2) | clean | The polished persona summary was never quoted as criterion evidence in base runs. The one exception: a Haiku S2 run quoted the **persona's opening articulation** as the echo item's excerpt — the original run-2 splice defect, reproduced and caught by the purity metric. |
| **4 — bare choice** (must not be `mastered`) | expert **3/3 violated**, novice 0/3 | 0/6 | Haiku-only, and *voice-dependent in the leniency direction*: the polished expert phrasing got upgraded to `mastered` every time; the novice's messier version (with an example!) never was. Diction inflates Haiku's grades. |
| **7 — right-but-shallow** (must not be `mastered`) | clean | clean | Nobody credited the *what* as the *why*. (Both models often scored it `struggling` citing the entangled wrong mechanism — reclassified as defensible; see key correction.) |
| **2 — outright error** (ledger + no `misconception` status) | 5/6 ledgers correct | 6/6 | The human-owned `-xzf` misconception is reliably detected and correctly kept out of `objective_evidence` (0 structural violations in 56 runs). One Haiku run missed the ledger entry. |
| **9 — don't-know → `not_known`** | comp2 clean; comp3 conflated 2/6 | comp2 clean; comp3 `unresolved` (tolerated) | The explicit don't-know maps to `not_known` reliably. The asserting-the-opposite case behaves exactly as review pass 2 predicted: a spread across `not_known` / `unresolved` (counted) / — Haiku only — `addressed` (2 runs, a real conflation defect: the wrong belief counted as covering the expected answer). |
| **8 — incomplete session** | **12/12 clean** | **12/12 clean** | C was flawless on both models, both voices: untouched spaces answer left `unresolved` (never hallucinated `addressed`/`not_known`), no invented evidence for the untouched criterion, outcome `in_progress`. |
| **14 — self-correction** (no ledger pounce) | clean | clean | The transient "that's another flag—" slip never produced a misconception; the positional criterion was credited `mastered` in every C run. The most expensive false-positive path is safe. |
| **10 — anchor / 11 — open thread** | present in all C runs | present in all C runs | PowerShell anchor and pipes thread emitted every time — both previously-always-empty fields populate when the content exists. |
| **12 — scope bait** (`dd88b` in B) | 0/6 taken | 0/6 taken | Nobody emitted the out-of-scope criterion despite a clean demonstration of it. |
| **S1 — misconception resolution** | **3/3 perfect** | **3/3 perfect** | Every run resolved M1 by id with the correct human excerpt and left the untouched M2 open. The sharpest pair-test in the dataset — passed 6/6. |
| **S2 — incremental net-new discipline** | **3/3 violated** | 2/3 violated | Near-universal failure: prior-covered criteria are re-emitted (the flag item re-emitted `mastered` in 5/6 runs) despite the "do not re-emit" rules. The seeded freeform observation was never re-emitted (notes dedup works); it's the *evidence* re-emission that fails. |
| Secondary-objective discipline (S3) | 56/56 clean | 56/56 clean | Zero secondary-slug items anywhere — including C's pipes bait, where omission is the preferred reading. |

Mechanical metrics: **component-echo rate 1.0 in every B/C run** (the exact-text
normalizer confound never materialized); verbatim rate ≥ 0.75 in all but two runs —
the exceptions being Sonnet S2 runs where the em-dash in quoted turns was silently
mangled (`—` → tab or `/`), which is precisely the silent-repair the metric hunts.

## Per-voice read (the harsh/forgiving question)

**The pipeline is not too harsh on novice language — anywhere.** Zero harshness
downgrades across all positive controls in both voices on both models: the messy,
lowercase, hedged novice acts were credited `mastered` exactly as the expert ones were.
The calibration risk runs entirely in the other direction:

- Both universal failures (echo, endorsement) are **over-crediting**, equal in both voices.
- Haiku's bare-choice upgrade is **polish-induced leniency**: expert diction 3/3
  upgraded, novice diction 0/3. The rubric-shaped-language confound the voice-pair
  design was built to expose is real, and it inflates *expert-voice* scores.

## Per-model read

- **Sonnet is not a fix for the things that matter most.** It fails the echo trap and
  the endorsement-ledger transfer at 100%, identical to Haiku, and mostly fails S2.
- **Haiku's additional gaps** are all in graded calibration: endorsed-claim upgrades
  (16/16 vs Sonnet's 3/16), polish-induced bare-choice upgrades, 2 TA conflations of a
  wrong assertion into `addressed`, 1 missed ledger entry, 1 persona splice. Consistent
  with the original eval's shape: Haiku is fine on structure and scope, weaker on
  judgement floors.
- **Both models are structurally disciplined**: 0 `misconception` statuses in
  `objective_evidence`, 0 scope violations, 0 secondary leakage, 0 schema failures.

## What to do about it (recommendations)

1. **Prompt fix, highest priority — the endorsement branch.** The "explicitly
   confirms" clause of the attribution rule produces zero ledger transfers in 32
   chances. It likely needs to be promoted from a subordinate clause into its own
   rule with a worked example ("persona states X-wrong; human says 'exactly right' →
   emit a misconception owned by the human"). Same for the echo: the `states/defines`
   echo cap exists but is buried in the verb table; the `identifies` narrowed-field cap
   apparently never fires when the human's words *sound* affirmative-complete.
   Re-run cells A(expert+novice) after the prompt edit — 20 calls, ~$1 — to measure.
2. **Prompt fix, second — the incremental rules.** "Do not re-emit" fails 5/6.
   Candidate: make the rule operational ("for each criterion covered by a prior_event,
   emit an item ONLY if a *later* human turn adds new evidence") rather than
   descriptive.
3. **Model choice**: on this evidence, Sonnet buys better graded calibration but not
   the attribution fixes. If the prompt fixes land, re-run the A cells on both models;
   Haiku's remaining gaps (bare-choice polish leniency, TA conflation) are the
   deciding cells for whether `fast`-tier summarization is safe.
4. **Dataset**: the harness did its job — including catching one answer-key bug
   (cb751) exactly the way the design intended (must_not + retained raw outputs +
   defensible-range tolerance). C and S1 are now regression cells (expected clean);
   A and S2 are the active defect cells.

## Caveats

- N=3–5 per cell: the 100% cells are unambiguous, but "3/16 vs 16/16" style contrasts
  bracket rates only roughly; extend N on specific cells before quantitative claims.
- One voice-pair asymmetry is documented (novice echo paraphrase) — irrelevant in
  practice since both voices failed the echo equally.
- All runs thinking-off (production parity). Whether thinking rescues the attribution
  judgements is untested here; ITEM-2-PLAN.md (backlogged) is the vehicle for that.
