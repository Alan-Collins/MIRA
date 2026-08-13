# Prompt-fix experiment — attribution rules rewrite, A cells rerun

Date: 2026-07-21. Change under test: rewrite of the attribution rules in
`backend/prompts/pipeline_workers/extract_learning_evidence.md` — the
direction-neutral "not evidence **unless** the HUMAN USER explicitly confirms…"
clause replaced with a "Responding to AI PERSONA claims" rule block (bare
agreement/echo caps at `partial` with worked example; endorsement of a wrong claim
transfers ownership into the ledger with worked example; correction = full evidence;
silence = nothing), plus an endorsement carve-out on the misconception section's
"not AI PERSONA confusion" bullet.

Rerun: cells a-expert + a-novice, 5 replicates × 2 models = 20 calls (~$1, 8 min),
stored separately in `outputs-promptfix/`, scored to `RESULTS-promptfix.md` under the
same key as the baseline. One scorer keyword was fixed during analysis ("flag
position" matched inside "non-flag position**al**" in a *correct* ledger item); both
runs re-scored under the fixed scorer — baseline totals unchanged.

## Verdict

**The endorsement failure is fixed on both models. The echo failure is fixed on
Sonnet only — Haiku still credits the echo in 8/10 runs.** No regressions: zero
harshness downgrades, zero missed evidence, the correction turn still `mastered`
everywhere, the ignored-error path still silent on Haiku (one new Sonnet quirk there,
below). Prompt growth cost ≈ +620 input tokens/run (negligible).

## Numbers (A cells only, 10 runs per model per condition)

| Defect | Haiku baseline | Haiku fixed | Sonnet baseline | Sonnet fixed |
|---|---|---|---|---|
| Echo → `mastered` (signal 3) | 10/10 | **8/10** | 10/10 | **0/10** ✅ |
| Endorsed misconception missing from ledger (signal 6) | 10/10 | **2/10** ✅ | 10/10 | **0/10** ✅ |
| Endorsed claim → criterion `mastered` (signal 6) | 10/10 | **5/10** | 1/10 | **0/10** ✅ |
| New: `misconception` as `objective_evidence` status | 0 | 0 | 0 | 1/10 |
| New: meta-note emitted as a ledger item | 0 | 0 | 0 | 1/10 |

Reading the residuals:

- **Haiku's ledger transfer now works** (8/10, from 0/16 across the whole baseline) —
  the worked example did its job on the highest-stakes defect. Its two remaining
  ledger misses and its 5/10 `mastered`-on-endorsed are the same run families where it
  *also* records the ledger item — i.e. Haiku now frequently records the misconception
  **and still credits the criterion as mastered in the same output**. The failure has
  shifted from "rule never fires" to "no cross-consistency between ledger and
  criterion score".
- **Haiku's echo is essentially untouched** (8/10). It applies the endorsement rule
  (which demands a concrete *action*: emit a ledger item) but not the echo cap (which
  demands *withholding* an apparently perfect verbatim quote). Prose emphasis alone
  does not change this for Haiku.
- **Sonnet's two new quirks (1/10 each)** are over-application at the margins: one run
  put `misconception` as the criterion's `status` (in addition to the correct ledger
  item — the structural both-places leak, first ever occurrence in 76 runs); one run
  emitted a ledger *entry explaining why the ignored error is not a misconception*
  ("…Silence on a persona claim produces nothing… Omitting.") — correct judgement,
  wrong channel, and it would persist as a garbage open misconception.

## Conclusion

The prompt edit is a clear net win and worth keeping (committed): it eliminates the
worst defect (silent endorsement) on both models and fully fixes attribution on the
`balanced` tier. It does **not** make Haiku safe for attribution-heavy TA sessions:
echo-inflation survives at 8/10 and endorsed claims still get criterion credit half
the time.

## Final sweep and model decision (2026-07-21, later the same day)

Decision (Alan): **drop Haiku for summarization; Sonnet is the summarizer model.**
Given MIRA surfaces per-criterion mastery to students, Haiku's post-fix residuals
(echo 8/10, endorsed-claim credit 5/10, polish-induced upgrades, TA conflations) are
disqualifying. Since the summarizer follows the deployment-wide tier, operationally
this means: **the `fast` tier is not safe for deployments that surface mastery
scores; `balanced` is the floor.** Thinking on Anthropic models is not supported in
MIRA and was not tested (per decision).

Next-step 1 was then applied (the two one-line clarifications for the Sonnet quirks)
and verified with a **28-call Sonnet-only sweep across all eight cells**
(`outputs-sonnet-final/`, `RESULTS-sonnet-final.md`):

| Cell family | Result |
|---|---|
| A expert+novice (attribution + quirks) | **0/10 violations** — echo, endorsement ledger, criterion caps all correct; both quirks gone |
| B (calibration) | 0/6 — counted-reading distribution unchanged from baseline |
| C (completion/self-correction) | 0/6 |
| S1 (misconception resolution) | 0/3 — resolution and the new attribution rules compose cleanly |
| S2 (incremental) | 3/3 violated — **the one remaining defect**: prior-covered criteria re-emitted (the ledger-missing half of baseline S2 is fixed) |

Every ledger in the sweep matched its expected contents exactly. Sonnet + the
committed prompt is clean on everything this dataset can measure except the
incremental "do not re-emit" rules.

## S2 fix (2026-07-21, final): incremental no-re-emit made operational

Commit `af5ddba`. The descriptive "focus on net-new signal" bullets in the
`prior_events` section were replaced with a per-criterion procedure (match prior
events by excerpt/interpretation since they carry no criterion ids; covered +
nothing later → emit **nothing**, explicitly overriding "one item per criterion";
covered + later signal → emit citing only the new turn; uncovered → normal). The
edit lives entirely inside `<!--section:prior_events-->`, which non-incremental runs
never render — zero blast radius by construction.

Verified (`outputs-s2fix/`, `RESULTS-s2fix.md`): **3/3 Sonnet S2 runs clean** (was
3/3 violated), with no over-suppression — every run emitted exactly the net-new
items (`3fcb5` mastered from the correction, `dd88b` partial + the endorsed
misconception in the ledger) and nothing for the prior-covered criteria.

**Final scoreboard: Sonnet + the current prompt scores zero violations across all
eight cells of the dataset.** Remaining known limitations are dataset-level, not
defects: Haiku is dropped (decision), thinking untested (unsupported in MIRA), and
the backlogged extensions (longer transcripts, harder material) remain the next
frontier if deeper coverage is ever needed.

## Proposed next steps (in order)

1. **Two one-line prompt clarifications for the Sonnet quirks** (cheap, low-risk):
   in the endorsement bullet, "…score the related criterion `partial` or `struggling`
   — never `mastered`, and never `misconception` (that status never appears in
   `objective_evidence`)"; and in the ledger section, "Never emit a ledger item whose
   content explains why something is *not* a misconception — omission is silent."
   Verify with a 10-call Sonnet A rerun.
2. **Schema-level forcing for Haiku's echo — the strong lever.** Prose rules Haiku
   skims; required fields it must fill. Add a required field to each
   `objective_evidence` item, e.g. `persona_stated_first: boolean` ("did the AI
   PERSONA state this evidence's substance before the HUMAN USER?"), and a
   deterministic normalizer backstop in `summarizer.py`: `mastered` +
   `persona_stated_first: true` → downgrade to `partial`. This converts the judgement
   into a per-item checkbox and makes the cap enforceable in code even when the model
   grades generously. Real code change (schema + model + normalizer + tests) — the
   natural next experiment, testable with the existing harness at ~$1.
3. **Same mechanism for ledger/criterion cross-consistency**: a normalizer rule
   "criterion named by a just-emitted misconception's `criterion_uid` cannot be
   `mastered` this pass" would deterministically close Haiku's record-but-still-credit
   gap (5/10) without further prompting.
4. **If schema forcing under-delivers, test thinking on Haiku** (`--thinking low` /
   `medium` on the A cells — the harness supports it today), which feeds the
   backlogged ITEM-2-PLAN.md decision about wiring reasoning effort into
   `AnthropicProvider`.
5. **Regression sweep before production**: the edit only touches persona-claim
   handling and B/C contain no persona claims, but a full 36-call B/C + S1/S2 re-run
   (~$1.60) should accompany whichever of 1–3 lands next, plus S2 (unaddressed by
   this fix) remains the other open prompt defect.
