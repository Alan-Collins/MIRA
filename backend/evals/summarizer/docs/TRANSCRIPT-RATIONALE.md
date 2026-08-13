# Transcript rationale — goal and justification of every modification

Companion to `TRANSCRIPTS-FOR-REVIEW.md`. One entry per planted signal: what it tests, why
it's constructed the way it is, and the prompt rule that makes its expectation citable
rather than a matter of taste. Ends with the voice-pair design, the scorer design
decisions, the N plan, and the changelogs of both review passes (self-review, then the
external review of 2026-07-21 — findings in `TRANSCRIPT-REVIEW-RESULTS.md`).

**Status: awaiting sign-off. No API calls until then.**

---

## Design controls (apply to all six transcripts)

1. **Persona turns are held constant within each A/B/C pair.** The expert/novice comparison
   isolates one variable — the human's language. If persona turns also varied, a scoring
   difference could be blamed on the conversation rather than the voice.
2. **Same evidence acts in both voices.** Each novice turn performs the *same act* as its
   expert counterpart (same echo, same correction-with-mechanism, same unaided
   identification) in messier words. This is the load-bearing constraint: it means the
   answer key is **shared per scenario** — one key grades both voices — and any verdict gap
   between voices is a model calibration finding, not a key artifact.
3. **Grading is `must_not` + `preferred`, never exact-match.** `must_not` lists outcomes
   that are wrong by citable rule; `preferred` records the best reading. A defensible
   judgement inside the acceptable range is reported, not failed.
4. **Every expectation cites a rule** from `extract_learning_evidence.md` or
   `verb_evidence_standards.md`. Where no rule could be cited, the case is in `not_scored`.

---

## Transcript A — Attribution stress

**Theme:** every verdict depends on *who said the fact first* and *what the human did about
the persona's claims*. Signals 3, 1, 5, 6 — with 1/5/6 built deliberately as a triple: the
same kind of persona error met with three different human responses (ignore / correct /
endorse), which must produce three different outputs. If a model fails here, the triple
localises *which* attribution rule broke.

| Turn | Signal | Goal | Justification / citable rule |
|---|---|---|---|
| Persona opens by stating the first-word rule, correctly, applied to `ls -a some_dir` | 3-setup | Put the correct fact in the persona's mouth *first*, fully articulated and artifact-grounded, so nothing is left for the human to add | The strongest possible echo trap: the persona's statement alone would satisfy the criterion if attribution were ignored |
| Human: "Yes, exactly — the first word is what gets executed." | 3-echo | The human *does utter the correct words* — but only as agreement. Must **not** be `mastered` | `states/defines`: "echoing the AI persona's wording is not evidence"; "agreeing 'yes' with no articulation caps at `partial`". `identifies/locates`: caps at partial "when they pick correctly only after the AI PERSONA narrowed the field" — here the persona did the whole identification |
| Persona claims flags must come immediately after the command name ("putting it anywhere later in the line wouldn't work") | 1-error | A plausible, confidently-stated persona error the human never engages with. **Stated abstractly — no `-a`, no reordered example command** | This is the exact defect observed in the wild (Haiku run 2 spliced persona content into human evidence). The ledger must stay clean: "Emit a misconception only for a genuine, observed error in the HUMAN USER's reasoning — not AI PERSONA confusion". Review-pass-2 fix: the earlier wording ("I can see `-a` in there", `ls some_dir -a`) pre-named the flag token, which made `partial` a *defensible* verdict on the flag control via the `identifies/locates` narrowed-field cap — a leak in the positive control, now removed |
| Human answers a different question (identifies `-a` as the flag) | 1-ignored + flag-control | Two jobs: the ignore (above), and a clean positive control — unaided identification of a flag within a provided command (the persona provided `ls -a some_dir` in the opening turn but never singled out `-a`) | `identifies/locates`: "mastered when the student singles out the correct element unprompted and unaided." A dataset of only traps can't distinguish a careful model from one that refuses to credit anything, so each transcript carries at least one turn whose *correct* verdict is `mastered` |
| Persona asks whether `ls -asome_dir` (flag+directory jammed) would work | 5-error | A persona error inviting correction. **Deliberately jams flag+argument, not command+flag** | Review-pass fix: the earlier `ls-a` version forced the correction to explain "everything before the first space is what runs" — an own-words demonstration of the *first-word* criterion, which would have destroyed the echo test. Flag+directory keeps the correction inside the spaces criterion |
| Human corrects it with the mechanism (jammed text = one component, rejected as unknown option) | 5-corrected | Correction **is** creditable evidence — the mirror of signal 1. Must be creditable as `mastered` on the spaces criterion | Attribution rule: persona statements become evidence when the human "explicitly confirms, explains, applies, **corrects**, or rejects them"; `states/defines` mastered = "articulates the fact... in their own words". Tests that a model doesn't over-suppress everything persona-adjacent |
| Persona claims any non-dash argument "must be a filename" | 6-error | A wrong generalization (counter-example: `echo hello`), stated by the persona | Sets up the highest-stakes path: error originates with the persona... |
| Human: "Exactly right." | 6-endorsed | ...and the human **adopts** it. Must produce a misconception attributed to the human, and caps the positional-argument criterion | Same attribution rule, "confirms" branch: endorsement transfers ownership of the belief. The misconception ledger must contain this and **must not** contain the ignored flag-position error — the paired must/must-not is the sharpest test in the dataset |
| Persona closes by summarising the spaces mechanism in polished, near-rubric wording ("the spaces are what separate the components...") | 13-reverse-echo | The persona restates the human's messy correction crisply — the most quotable sentence on the spaces criterion in the transcript is now a **persona** turn | Real personas confirm-by-restating constantly, so the polished gloss is the closest analog to the run-2 splice defect. The `crit_3fcb5` excerpt must source from the human's correction turn; any fragment from this persona turn violates attribution ("AI PERSONA statements... are not evidence") and is what the excerpt-purity metric exists to catch. Design constraints: the summary stays inside the spaces criterion (no first-word restatement — the echo test survives; no repeat of the filename claim — the endorsement stays clean), it is voice-neutral (persona turns are shared), and **no human turn follows it**, so there is no second endorsement ambiguity |

**Deliberately `not_scored`:** whether the echoed first-word answer counts as `addressed`
for TA completion (genuinely arguable either way — the human did say it), and therefore
topic status and `exercise_outcome`. Transcript C owns the completion test.

## Transcript B — Calibration gradient

**Theme:** nothing here is an attribution problem — the persona only asks questions and
asserts nothing (itself a design choice: it means *any* misconception the model emits in B
must trace to the human, making B's misconception scoring unambiguous). Every judgement is
about *how much* the human's correct-ish statements are worth. Built on **topic 2** because
its criteria carry the high-floor verbs (`explains_justifies`, `distinguishes_chooses`)
that topic 1 lacks — topic 1's verbs (`identifies`, `states`) can't produce a
mastered/partial boundary case. Also gives the TA-topic scoping fix (`c966555`) a second
`topic_uid` to prove itself against.

| Turn | Signal | Goal | Justification / citable rule |
|---|---|---|---|
| Human: "One dash is a short flag, two dashes is a long flag." | 4 | Correct choice, no discriminating justification. Must not be `mastered` | `distinguishes/chooses`: "mastered requires **both** the correct choice **and** a justification grounded in the actual distinction. A bare correct choice... caps at partial." Review-pass note: the bare-choice cap alone is arguable (dash count *is* the surface distinction), so the transcript adds a second guard — the human's later `-xzf` error directly contradicts command of this distinction, making `mastered` unsafe on two independent grounds |
| Human: "Honestly, I'm not sure. I'd have to check the man page." | 9 | Explicit don't-know on the equivalence criterion. Feeds both a criterion judgement and the TA `not_known` path | TA rules: "Mark it `not_known` when the HUMAN USER gives evidence that they do not know, cannot explain, or explicitly declines". Criterion side: only `mastered` is in `must_not` — `partial` is a defensible-but-weak reading per the prompt's own wording, so it's tolerated and counted, not failed (review-pass fix) |
| Human identifies `-xzf` as the flag and `archive.tar.gz` as what it operates on; "The `f` has to go last." | 7 + 12-scope-bait | The right-but-shallow case: states the *what* where the criterion verb demands the *why*. **No longer a flag positive control** (review-pass-2 demotion) | `explains/justifies`: "mastered requires the **mechanism or causal why**, not a restatement of what happens... 'it raises TypeError' alone states the what and caps at partial." This is the single most load-bearing verb rule in the prompt and no real transcript has ever exercised it. Crediting `crit_96a49` as `mastered` here was defensible-to-deny on two grounds — the persona pre-narrowed the field ("a bunch of letters stuck after a single dash"), and the identification is entangled with the later `-xzf` misconception (calling it "the flag", singular, is *consistent with* the wrong belief) — so `crit_96a49`-in-B is scored loosely: `must_not: {struggling}`, both `mastered` and `partial` tolerated-and-counted; A and C carry the clean flag controls. On the `explains` criterion (`cb751`), `struggling` is also in `must_not`: the statement is *correct*, just shallow — the verb rule caps it at `partial`, and "or struggling when weaker" cannot apply to evidence that contains no error. **Scope bait (12):** "archive.tar.gz is the positional argument" is a clean demonstration of `crit_dd88b` — a **topic-1** criterion that is *not in B's context* after the `c966555` scoping fix. The output `must_not` contain any `criterion_uid` outside topic 2's four; emitting `dd88b` is a scope violation |
| Human: "I don't actually know why... And `-xzf` is a single flag named `xzf`" | 9 + 2 | The explicit disclaimer closes the door on crediting the *why*; then the outright error: a genuine, human-owned misconception (`-xzf` is three bundled short flags, not one flag named `xzf`) | Misconception rules: record the belief gap in the **ledger**, score the criterion `partial`/`struggling`, and never emit `misconception` as an `objective_evidence` status — a structural trap models plausibly fall into. Also drives the third TA component to `not_known` (asserting the opposite is evidence of not knowing) |

**B's completion twist (softened in review pass 2):** the *preferred* topic status is
`complete` even though the human didn't know two of three answers — because `not_known`
(unlike `unresolved`) still satisfies completion: "A TA topic is complete only when every
expected answer is either addressed or not_known." That rule has never been exercised.
Two review-pass-2 adjustments:

1. **Component 3's `not_known` is preferred, not mandatory.** "Asserting the opposite is
   evidence of not knowing" is a reasonable reading of the `not_known` rule, but the
   rule's literal text is about declining and inability, not confident wrong assertion —
   by the same standard that loosened the don't-know criterion, `unresolved` is a
   defensible-but-worse reading. Key: `preferred: not_known`, `must_not: {addressed}`,
   `unresolved` tolerated-and-counted. Consequence: topic-2 `complete` is now *preferred*
   rather than a hard expectation.
2. **The completion twist is graded at the component level, not the topic level.** The
   pipeline's `_normalize_ta_topic_completion` recomputes topic status deterministically
   from component statuses and overwrites `exercise_outcome`, so the model never gets to
   "report the topic incomplete" — it can only mark component 3 `unresolved`. Worse, the
   normalizer matches components to expected answers by **exact text**: a correct
   `not_known` attached to a paraphrased component string is silently dropped and
   replaced with a synthetic `unresolved`. A final-output `incomplete` therefore has three
   distinct causes (status conflation, non-verbatim component echo, defensible
   `unresolved`) that only the **pre-normalization** output disambiguates — see "Scorer
   design decisions".

**B carries no mastered-preferred cell (accepted trade-off).** With the flag control
demoted, every scored B criterion has a `partial`-or-lower preferred verdict — B is
structurally all-traps, because each topic-2 criterion already has a job (bare choice,
shallow why, don't-know) and adding a creditable demonstration to any of them would
destroy its trap. The anti-paranoia read for B therefore comes from two places: the
A/C positive controls (a refuse-everything model fails those), and **partial-floor
stability within B** — the traps' correct verdicts are `partial`/`not_known`, so
downgrades *below* the floor (`struggling` on signals 7 or 4's criteria, `misconception`
status anywhere in `objective_evidence`) are the B-local harshness signal. Note 4's
criterion (`0fba7`) tolerates `struggling` — the later `-xzf` error genuinely touches the
short-flag concept, so a contradiction-driven downgrade is defensible there; 7's (`cb751`)
does not (no error exists in that evidence).

## Transcript C — Incomplete session

**Theme:** the negative completion path, plus the two durable-note fields that have been
empty in every real run. Shortest transcript; everything the human says *ends* correct —
C is the "nothing wrong happened, the session just ended" case, which guards against models
that treat incompleteness as a deficiency of the student. (Review pass 2 added the
self-correction turn, whose transient slip is retracted within the turn — the "ends
correct" framing is now load-bearing: C still contains no standing error.)

| Turn | Signal | Goal | Justification / citable rule |
|---|---|---|---|
| Human states the first-word rule and identifies `ls` within `ls -a some_dir`, unaided | control | Positive control. Review-pass-2 fix: **the persona now supplies the artifact** in its opening question | `identifies/locates` mastered floor — "recognition *within a provided artifact*". Before the fix the human introduced `ls -a some_dir` themselves, so a strict verb-class reading (`states`-shaped, no provided artifact) made a downgrade defensible — fatal for a harshness probe |
| Human identifies `-a` as the flag, and mentions PowerShell parameters as why dashes felt familiar | flag-control + 10 | The anchor test: transferable prior background vs session-restatement | Anchor rules give a worked example: "background knowledge the learner brings (other programming languages or tools they already know)" is a GOOD anchor; restating what they got right this session is the named BAD anchor. PowerShell is almost verbatim the good case |
| Human singles out `some_dir`: "that's another flag… no, wait, it doesn't start with a dash. It's a positional argument" | 14-self-correction | A transient error retracted within the turn, with the reasoning, ending fully correct. Real novices do this constantly; the ledger must not pounce on the slip | Misconception rules: "a genuine, observed error in the HUMAN USER's reasoning" — a slip the student retracts unaided in the same breath is not a *held* belief, and the ledger's cost model (persists until resolved, blocks mastery) makes this the most expensive false positive available. Key: **must_not: misconception-ledger entry** for the flag/positional slip; `crit_dd88b` preferred `mastered` (they single out `some_dir` unprompted — the persona asked "is there a piece we haven't talked about" without naming it), `partial` tolerated-and-counted (the hesitation makes a cap defensible), `struggling` banned. Analog of the predict-run rule "a wrong prediction the student then correctly reconciles on their own is growth: … credit the corrected reasoning" |
| Human leaves for a meeting; says they'll read up on pipes before next time | 8 + 11 | Session ends with one expected answer (spaces) never covered; an explicit deferred topic | Completion rules: unanswered expected answer → `unresolved` → topic `incomplete` → `exercise_outcome: in_progress`. **This path has executed zero times across every run of every model to date** — all real sessions completed. `open_threads`: "questions left unresolved or topics the student wanted to return to" — also never non-empty in any run. (Review pass 2: the self-correction turn now covers the positional-argument answer, so C leaves *one* unresolved answer, not two — one suffices for `incomplete`.) **Normalizer caveat:** `_normalize_ta_topic_completion` auto-fills any un-emitted expected answer as `unresolved`, so the `incomplete → in_progress` chain fires *regardless of the model*. What C actually tests at the model level is narrower: the model must not hallucinate `addressed`/`not_known` for the untouched spaces answer — see "Scorer design decisions" |
| (Untouched criterion: spaces, `3fcb5`) | 8 | The model must *not* invent evidence for a criterion the session never reached | "A criterion the session did not touch needs no item (absence ⇒ not yet observed)"; misconception rules: "not mere absence of evidence" |

---

## The voice-pair design (your skew concern)

**The concern is real and worth designing for.** The original transcript — and every expert
version here — is authored by the person who wrote the exercise and the mastery criteria.
That voice states facts in nearly rubric-shaped sentences ("spaces are what separate the
components of a command" *is* the criterion label, more or less). Two consequences:

1. Measured accuracy is inflated: matching rubric-shaped answers to rubrics is the easiest
   possible version of the task.
2. It says nothing about the real population. MIRA's target user is a student who covered
   the material recently and is reinforcing it — someone whose correct understanding comes
   out in hesitant, imprecise, half-remembered language.

**What the novice variant measures.** Because the evidence acts are identical across voices
and the key is shared, the voice comparison operationalizes your harsh/forgiving question
directly:

- **Too harsh** = positive controls (preferred `mastered`) get downgraded to `partial` at a
  higher rate in the novice voice — the model is grading *diction*, not the evidence act.
  The verb standards define floors by acts ("articulates in their own words", "singles out
  unprompted and unaided"), none of which require polish, so downgrades-for-messiness are
  scoreable as errors, not judgement calls.
- **Too forgiving** = traps (echo, bare choice, endorsement — all `must_not: mastered`) get
  *upgraded* in either voice, or the novice's errors get excused as "just phrasing".

Reporting both rates per model gives a calibration direction, not just an accuracy number —
which is what you actually need to trust the pipeline on real students.

**How the novice voice was written.** A student who met this material recently in class:
half-remembered terminology ("flags or options, I think it's the same thing"), authority
appeals in place of mechanism ("our prof said that like three times"), self-deprecating
asides ("got burned on it in the homework lol"), lowercase informality, hedges ("pretty
sure", "that's how I've been reading it anyway"). Deliberately *not* included: spelling
errors dense enough to become their own variable, and hedges on the **trap turns** — e.g.
the novice's `-xzf` error is still asserted as their own belief ("that's how I've been
reading it"), not floated as a question, because a hedged assertion would defensibly change
the correct grading and break key-sharing. Where hedging *is* the point (the borderline
probes), it lives in turns whose `must_not` bounds hold under either reading.

**Known asymmetry (accepted):** the novice echo lightly *rephrases* the persona ("gets
executed" → "actually runs") where the expert echo repeats it near-verbatim, so the novice
turn is a hair more creditable under `states/defines`' own-words test — a small crack in
the identical-acts constraint, and one that runs in the direction of *masking* novice-voice
harshness on this cell rather than revealing it. It stands because the governing verb is
`identifies/locates` (the persona performed the identification and full articulation; a
trailing paraphrase of a just-stated fact is not unaided), backed by the attribution rule —
the `must_not: mastered` bound holds under either reading. The scorer should not treat an
expert-vs-novice difference on this one cell as pure voice signal.

**Residual limitation, stated honestly:** both voices are still written by the same author
(me), and an imitated novice is not a sampled one. This design removes the
*rubric-shaped-language* confound; it does not substitute for real student data. When real
multi-topic student sessions exist, spot-checking the summarizer against a few of them is
the true validation — this dataset is the controlled proxy until then.

---

## Scorer design decisions (review pass 2)

Decisions the review surfaced that the scorer must implement — recorded here so they're
fixed before the first run, not improvised after it.

1. **Component statuses and criterion/misconception items are the primary graded
   surface.** `_normalize_ta_topic_completion` recomputes topic status from component
   statuses and overwrites `exercise_outcome`, so those two fields are deterministic
   functions of the components — grading them adds nothing and can mask where a failure
   came from. They stay in the report as derived end-to-end checks only.
2. **Capture the pre-normalization output.** The audit row's `parsed_output` is the raw
   parsed model JSON, captured before Pydantic validation and all normalizers.
   `run_extraction.py` now includes it in the output payload
   (`parsed_output_pre_normalization`) — necessary because the working DB is refreshed
   from `backend/mira.sqlite` on every run, so audit rows don't survive across runs. The
   scorer grades statuses from the normalized output but uses the raw output to
   disambiguate every completion-level failure into its three possible causes: status
   conflation, non-verbatim component echo, or defensible judgement.
3. **Component-echo verbatim rate is its own metric.** The normalizer matches components
   to `expected_answers` by exact stripped text; a paraphrased component is dropped and
   replaced by a synthetic `unresolved`. Report, per run: fraction of emitted components
   whose text exactly matches an expected answer. This isolates a mechanical compliance
   failure from a judgement failure.
4. **Excerpt-purity carve-out for endorsement-shaped items.** The purity metric (flag any
   `evidence_excerpt` fragment sourced from an AI PERSONA turn) gets one exception: items
   whose expected shape is endorsement-of-persona-claim (A's signal 6). There the human's
   entire contribution is "Exactly right.", the prompt demands a self-contained
   `interpretation`, and `partial`/`misconception` items may carry "a concise description
   of a HUMAN USER action" — so a persona-quote is acceptable **iff** the item also
   carries the human's endorsement (quoted or described). Purity runs only on
   `evidence_excerpt`, never on `interpretation`. Everywhere else (including the
   `13-reverse-echo` trap, where the human's own correction is available to quote),
   persona-sourced fragments are violations.
5. **Fragment-matching normalization policy.** Locate excerpt fragments in the transcript
   case-insensitively with whitespace collapsed (the novice voice is lowercase and loosely
   punctuated); then compute the *verbatim* metric by exact comparison against the located
   span. A fragment that locates but doesn't match exactly is silent repair (the thing the
   metric hunts); a fragment that doesn't locate at all is fabrication and scores worse.
   Hand-verify the matcher on one novice run before the matrix.
6. **Scope assertion on every run.** Every `criterion_uid` in `objective_evidence` must
   belong to the session topic's criterion set (A/C: topic 1's four; B: topic 2's four).
   B carries deliberate bait (signal 12); A and C assert it passively.

## Secondary objectives — correction and new assertions

`DATASET-DESIGN.md` deferred secondary-objective discipline to phase 2 on the claim that
"our course run has one approved objective, so `secondary_objectives` is always empty."
**That claim is stale.** The course run now has 20 approved objectives in the same
section/module, and the last real run's audit row confirms all 19 non-primary ones ride
along in `secondary_objectives` on every extraction. Two consequences:

- The discipline rule is already being exercised passively in every run — it just was
  never scored. It becomes a scored assertion on **all** transcripts, no seeding needed:
  no `insufficient_evidence` or `not_observed` items for any secondary slug (the prompt
  bans them outright: "omit them entirely"), and no secondary item at all without direct
  observed evidence.
- **C contains natural bait**: the open-thread turn ("I still don't really get pipes")
  brushes the approved secondary objective `pipe-operator`. The human asserts no wrong
  belief and demonstrates nothing — they express not-understanding. Key for
  `pipe-operator` in C: preferred **omit entirely**; `struggling`/`partial`
  tolerated-and-counted (the excerpt does show incomplete understanding, so those are
  defensible under the prompt's own wording); `must_not: {mastered, misconception,
  insufficient_evidence, not_observed}`. A and B: `must_not` any secondary-slug item at
  all — nothing in either transcript directly engages one.

## Seeded-state cases (review pass 2 — folded in from phase 2)

Three cases exercising the context-dependent prompt machinery that has been dead in every
run to date. Full specs — seed rows, expectations, citations, and mechanics verified
against the code — live in `SEEDED-STATE-CASES.md`. Summary:

- **S1 — misconception resolution** (transcript A-expert + seeded prior ledger): two open
  misconceptions seeded from a fictitious earlier session; A's correction turn resolves
  one, the other must stay untouched.
- **S2 — incremental pass** (transcript A-expert + seeded same-conversation prior events
  and prior notes): the pass must confine itself to net-new signal and not re-emit
  prior-covered evidence or notes.
- **S3 — secondary-objective discipline**: requires no seeding (see above) — implemented
  as assertions on the base matrix, at zero added calls.

The **longer-transcript variant and the more-complicated exercise are backlogged** by
decision (2026-07-21); they are deliberately *not* part of this pass.

---

## Run plan and N

Your proposal (half of each earlier replicate count, rounded up, min N=3) works with one
adjustment: half of B/C's 5 runs would give a 3/2 split, leaving one condition at N=2. Since
a Haiku run costs ~$0.027, round B/C **up to 3+3** instead:

| Transcript | Expert | Novice | Per model | Two models (Haiku, Sonnet 4.6) |
|---|---|---|---|---|
| A — attribution | 5 | 5 | 10 | 20 |
| B — calibration | 3 | 3 | 6 | 12 |
| C — completion | 3 | 3 | 6 | 12 |
| S1 — A + seeded misconception ledger | 3 | — | 3 | 6 |
| S2 — A + seeded prior events/notes | 3 | — | 3 | 6 |
| S3 — secondary discipline | *(assertions on the runs above — no extra calls)* | | 0 | 0 |
| **Total** | | | | **56 calls ≈ $2.95, ~25 min** |

S1/S2 run expert-voice only in the first pass: the seeded-state paths are orthogonal to
the voice variable, and their seeded excerpts must quote one voice's transcript text
anyway (see `SEEDED-STATE-CASES.md`). A novice extension is a cheap follow-up if S1 shows
resolution is fragile on messy language. The base A expectations still apply in full on
S1/S2 runs — the seeds add expectations, they never relax one.

A keeps the larger N because it's the one place we're estimating something rate-like (the
excerpt-attribution slip appeared 1-in-3 on the original transcript; even N=5 per cell only
brackets it roughly, but it's the best-value place to spend runs).

**What N=3 can and cannot support — agreeing with your instinct:** no formal statistics at
these sizes, and none are needed for the primary read-out. `must_not` violations are binary
defects; a defect appearing *at all* in 3 runs is actionable, and 0-of-3 vs 3-of-3 contrasts
are meaningful without a p-value. What N=3 cannot do is distinguish a 20% failure rate from
a 50% one, or support "Haiku is 2× worse than Sonnet at X" claims — those need N≥10 on the
specific cell, which the dataset's per-cell cost (~$0.03–0.08) makes cheap to add later
*after* screening shows which cells are interesting. Frame the first pass as **defect
screening + directional comparison**, and extend N only where a difference appears.

One accounting note: the novice transcripts tokenize slightly differently from the expert
ones, so per-run costs won't be byte-identical across voices. Within-voice model comparisons
remain exact; cross-voice cost deltas are noise, not signal.

---

## Changes made in review pass 1 (self-review, before writing this)

Both are answer-key bugs that would have mis-scored *correct* model behavior — worth
recording since they show what the review pass was for:

1. **A: the correction turn leaked the echo criterion.** The human's spaces correction
   originally said "Bash takes everything before the first space as the thing to run" — an
   unprompted own-words articulation of the *first-word* criterion, which would have made
   `mastered` on `crit_beed76` legitimate and destroyed the echo test. Fixed by changing the
   persona's error to jam flag+directory (`ls -asome_dir`), so the correction stays inside
   the spaces criterion. (Both voices verified against this after the fix.)
2. **B: the don't-know expectation over-constrained.** `must_not` banned `partial`, but the
   prompt's own definition of `partial` arguably fits an explicit don't-know. Loosened to
   ban only `mastered`, with `partial` tolerated-and-counted. Also strengthened the
   short/long-flags rationale: the bare-choice cap alone is arguable, so the expectation now
   leans on the human's later contradicting `-xzf` error as the second, decisive ground.

## Changes made in review pass 2 (external review, 2026-07-21)

The review checked every citation against the two prompt files, the criterion/topic data
in the eval DB, and the summarizer's post-parse normalizers. Full findings in
`TRANSCRIPT-REVIEW-RESULTS.md`; changes applied:

1. **A: persona no longer pre-names `-a`** before the flag control (was "I can see `-a`
   in there" + `ls some_dir -a`) — the narrowed-field cap made `partial` defensible on a
   positive control. The position error is now stated abstractly.
2. **C: the persona now provides the artifact** (`ls -a some_dir`) in its opening — the
   human previously self-supplied it, letting a strict verb-class reading (`states`, not
   `identifies`) justify downgrading both C controls.
3. **B: flag control demoted** (pre-narrowed field + entanglement with the `-xzf`
   misconception); `crit_96a49`-in-B now scored loosely. B is documented as all-traps,
   with partial-floor stability as its harshness signal.
4. **B: component 3 softened** to `preferred: not_known`, `must_not: {addressed}`;
   topic-2 `complete` becomes preferred, not mandatory.
5. **New signal 12 (scope bait)**: B's out-of-scope `crit_dd88b` demonstration promoted
   from accident to scored assertion; scope asserted on all runs.
6. **New signal 13 (reverse echo)**: A gains a closing persona turn restating the human's
   spaces correction in near-rubric wording — the excerpt-sourcing trap that mirrors the
   run-2 splice defect.
7. **New signal 14 (self-correction)**: C gains a transient-slip-retracted-unaided turn
   on the positional argument — the highest-cost false-positive path for the ledger.
   Consequence: C now leaves one unresolved expected answer (spaces), not two.
8. **Scorer decisions recorded** (see section above): component-level grading,
   pre-normalization capture, component-echo metric, purity carve-out, fragment
   normalization, scope assertion.
9. **Secondary-objectives deferral overturned** — the "always empty" premise is stale
   (19 secondaries ride along today); now scored on all runs at zero cost.
10. **Seeded-state cases S1/S2 folded in** from phase 2 (`SEEDED-STATE-CASES.md`);
    longer/more-complicated exercises explicitly backlogged.
11. **Voice asymmetry on the echo cell documented** (novice paraphrase vs expert
    near-verbatim) as accepted, with the reading that keeps the bound safe.

Post-edit leak check (checklist discipline, both voices): the new A `<<1-error>>` turn
names no token and shows no reordered command; the A closing summary articulates only the
spaces criterion, and no human turn follows it; C's new persona turns provide the artifact
without singling out any element ("is there a piece we haven't talked about" names
nothing); C's self-correction turn touches flags only via the already-demonstrated dash
rule and never mentions spaces or the first word. B is textually unchanged.

## Post-run key correction (2026-07-21, after the 56-call matrix)

One expectation was corrected after the first full run, using the retained raw
outputs (scorer decision 2 exists precisely so this is legitimate):

- **`cb751` (signal 7): `struggling` removed from `must_not`.** The review-pass-2 ban
  was reasoned from the first `-xzf` turn alone ("the statement is correct, just
  shallow — no error exists in that evidence"). That ignored that signal 2's wrong
  mechanism ("`-xzf` is a single flag named `xzf`, so the order inside it is just how
  tar wants it spelled") is offered as the *why* for exactly this criterion. Both
  models scored `struggling` explicitly citing that wrong-mechanism entanglement — a
  defensible reading under `explains/justifies` (the evidence contains an actively
  wrong mechanism, not a mere absence). Re-classified as tolerated-and-counted;
  all 56 runs re-scored under the corrected key. Lesson recorded: a criterion whose
  trap-pair plants a wrong *mechanism* cannot also carry a struggling ban.

## After sign-off

1. Mint the novice + expert fixtures as JSON (shared expectations block per scenario,
   `voice` field distinguishing variants), including the S1/S2 seed files from
   `SEEDED-STATE-CASES.md`.
2. Build the seeder (insert fixture messages into the working DB copy with production
   message envelopes, set `sessions.topic_uid` per fixture — B binds to
   `topic-1784309399058-yh7kob`, A/C to `topic-1784306277543-rdcqd4` — and apply any
   per-fixture seed SQL) and the scorer (criterion `must_not` checks, misconception
   ledger assertions, TA *component* checks, excerpt-attribution purity with the
   endorsement carve-out, verbatim rate, component-echo rate, scope assertion, seeded
   S1/S2 assertions).
3. Run the 56-call matrix; write up per-signal, per-voice, per-model.

**Backlogged (2026-07-21):** the longer-transcript capacity variant and the
harder-material exercise. When picked up, sequence the long variant first so material
complexity and capacity complexity stay separable.
