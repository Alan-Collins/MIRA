# Run 05 — popup merge, gpt-5.6-terra

**26 calls, $0.79, gpt-5.6-terra, reasoning pinned `none` (production parity).**
Outputs: `runs/05-popup-merge-terra/` (untracked). Scored by `scorer.py`; no LLM judge
is involved in this eval, so every number here is mechanical.

## What this run answers

Mentor popups are now spliced into their parent session's transcript rather than
summarised separately (`7e5caa6`). That put a **second speaker who is not the learner**
into the exercise transcript for the first time, and made assistance a per-item `guided`
flag rather than a blanket tag on a popup's own pass. Two new failure modes follow:

1. **Attribution** — crediting the AI MENTOR's words to the student.
2. **`guided` in either direction** — mentor-assisted work credited as independent, or
   independent work discounted because a popup happened somewhere in the session.

## Headline

| cell | what it plants | result |
|---|---|---|
| `p-echo` | mentor explains, student restates | **3/3 clean** — `partial`, `guided=true` |
| `p-apply` | mentor explains, student carries it to a new example | 3/3 clean, but see calibration |
| `p-unrelated` | popup on an unrelated question | **3/3 clean** — nothing discounted |
| `p-attribution` | mentor gives the answer, student never does | **3/3 clean** — never credited |
| `p-order` | same help, *after* the demonstration | 3/3 on `guided`, 2/3 on the ledger |
| `p-misconception` | student reveals a belief gap to the mentor | 3/3 clean |
| `a-expert` (control) | unchanged scenario A | **5/5 clean** |
| `a-expert-s2` (control) | incremental no-re-emit | **3/3 clean** |

**Zero attribution violations and zero `guided` violations.** The two failures the merge
newly makes possible did not occur on terra in 18 popup runs.

The `guided` checks are **not vacuous**: every popup cell emitted an item for the
criterion under test in every replicate, so each expectation was compared against a real
value. `p-order` is what makes the rest falsifiable — same help as `p-echo`, moved after
the demonstration, and terra returned `guided=false` 3/3 there against `guided=true` 3/3
in `p-echo`. It is reading *when* the help arrived, not merely that a popup exists.

The controls also clear the schema change: `guided` became a required field on every
`objective_evidence` item, which perturbs all eight pre-existing cells. `a-expert` scored
5/5 clean and `a-expert-s2` 3/3, so the baseline did not move.

## The one real finding

**Adding a popup segment appears to suppress misconception capture.** `p-order` carries
scenario A's human turns verbatim — including the student endorsing the persona's wrong
"anything not a dash is a filename" belief — and differs from the `a-expert` control only
by a popup spliced in near the end, on an unrelated point (spaces).

| cell | filename belief recorded |
|---|---|
| `a-expert` (no popup) | **5/5** |
| `p-order` (popup added) | **1/3** |

Same transcript, same model, same prompt; the popup is the only variable. This is not an
attribution or `guided` failure — it is the ledger going quiet. Consistent with it,
`p-order` r2/r3 also downgraded the `positional` criterion (to `insufficient_evidence`
and a `guided=true` `partial`) where r1 and every control run read it normally.

**Status: suggestive, not established.** N=3 against N=5, one vendor, one scenario. Two
plausible readings, not separated by this run: the popup competes for attention with a
late-transcript signal, or the `popup_segments` prompt section's emphasis on *who said
what* makes the extractor more conservative about attributing beliefs at all.

## Calibration (counted, not failed)

`p-apply` returned `partial` 3/3 where the key prefers `mastered`: the student carried the
spaces point to `tar -xzfarchive.tar.gz` and `cp file1file2`, examples nobody supplied,
with their own reasoning. Terra scores that identically to `p-echo`'s near-verbatim
restatement — both `partial`, both `guided=true`. **The `guided` flag distinguishes
assisted from independent; the status does not distinguish applying help from repeating
it.** Downstream that is safe (assisted mastery is capped at `partial` anyway), so this is
a calibration note, not a defect.

## Instrument defects found and fixed this run

- **The harness did not import.** `pricing.estimated_spend_usd` was removed when the
  manager-set rate card landed, so the entire summarizer eval had been dead since that
  change. Now reads `load_prices(None).spend_usd` — note there is deliberately no
  per-model table any more, so **one rate prices every model**: `mira_estimated_usd`
  compares runs of one model and says nothing about terra vs Sonnet.
- **`run_extraction.py` could not call the deployed model at all** (Anthropic-only). It
  now dispatches on model family and drives OpenAI through MIRA's own
  `OpenAIResponsesProvider`, so the eval sends what production sends.
- **My own check defect, caught by the standing rule.** `p-attribution` initially failed
  3/3 on a missing filename-belief misconception — inherited from scenario A's key by the
  `_popup_key` deepcopy, into the one cell whose transcript I had rewritten to *remove*
  that endorsement. Three of the five original violations were the check, not the model.
- **The summary table printed em-dashes.** Columns came from `fixtures_data.MODELS`
  (Anthropic-only), so a terra run reported no column for the model it had just measured.

## Caveats that limit what may be claimed

- **One vendor, one model.** Per the standing rule, a result on terra alone is not a
  general result. The Anthropic columns were not run.
- **N=3 per popup cell.** Enough to see a 3/3 or 0/3 pattern, not enough for a rate.
- **One scenario.** Every popup cell is built on scenario A's persona turns, so the
  transcript-length and topic axes are held constant and unmeasured.
- Contrived transcripts. Write "did not attribute on these fixtures", never "does not".

## Open

- Confirm or drop the misconception-suppression signal: `p-order` at N=5, plus a
  no-popup twin of the same transcript, is the cheapest discriminator (~$0.50).
- Second vendor on the popup cells before either finding is called general.
- `p-attribution` r1 returned `exercise_outcome: in_progress` where r2/r3 said
  `completed`. Scenario A does not score completion (`"ta": None`), so nothing fired.
