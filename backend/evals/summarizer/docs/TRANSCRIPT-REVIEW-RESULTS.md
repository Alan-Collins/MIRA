# Transcript review results

> **Implementation status (2026-07-21):** the pre-sign-off checklist at the bottom of
> this file has been implemented. Transcript fixes, key changes, and new signals 12–14
> are in `TRANSCRIPTS-FOR-REVIEW.md` + `TRANSCRIPT-RATIONALE.md` (see its "Changes made
> in review pass 2" changelog); scorer decisions are in the rationale's "Scorer design
> decisions"; seeded-state cases S1–S3 are specced in `SEEDED-STATE-CASES.md`;
> `run_extraction.py` gained `--seed-sql`, production-parity `prior_events`, and
> `parsed_output_pre_normalization` in its output payload. The longer-transcript variant
> and the harder-material exercise are **backlogged** by decision. The dataset remains
> **awaiting sign-off; no API calls until then.**

Review of `TRANSCRIPT-RATIONALE.md` + `TRANSCRIPTS-FOR-REVIEW.md`, checked against the
actual prompt rules (`backend/prompts/pipeline_workers/extract_learning_evidence.md`,
`backend/prompts/shared/verb_evidence_standards.md`), the exercise data in
`mira-eval.sqlite` (criterion uids, verbs, `ta_topics_json` expected answers), and the
summarizer's post-parse normalizers in `backend/src/mira/summarization/summarizer.py`.

**Bottom line: the conceptual approach is sound and better-designed than most hand-built
LLM evals — the `must_not`+`preferred` grading, the citable-rule discipline, the shared
answer key across voice pairs, and the ignore/correct/endorse triple are all genuinely
good methodology. But I found one structural issue that changes what two of the headline
tests actually measure (the pipeline's normalizer, F1), and three transcript-level defects
in the *positive controls* — the turns the harshness measurement depends on most (F2–F4).
All are fixable with small edits before sign-off. Details below, then answers to each of
your questions.**

---

## Part 1 — Findings (severity order)

### F1. The pipeline's normalizer rewrites TA completion — B's "twist" and C's negative path don't measure what the docs say they measure ⚠️ most important

`Summarizer._normalize_ta_topic_completion` runs *inside* `extract_learning_evidence`
(summarizer.py:564), before `run_extraction.py` ever sees the output. It does three
things that interact with your answer key:

1. **Topic `status` is recomputed deterministically** from component statuses
   (`complete` iff every component is `addressed`/`not_known`). The model's own topic
   verdict is discarded.
2. **`exercise_outcome` is overwritten** from the recomputed topic statuses (all
   complete → `completed`; any incomplete forces a model-claimed `completed` down to
   `in_progress`).
3. **Missing components are auto-filled as `unresolved`** — components are matched to
   `expected_answers` by **exact stripped text**; any expected answer the model didn't
   echo verbatim gets a synthetic `unresolved` placeholder, and any component whose text
   was paraphrased is silently *dropped and replaced* by that placeholder.

Consequences for the design:

- **B's completion twist** ("a model that conflates not-known with unresolved will
  wrongly report the topic incomplete") can only manifest at the **component level**.
  The model never gets to "report the topic incomplete" — only to mark component 3
  `unresolved`, which the normalizer then propagates. Grade the components as the
  primary signal; topic status and outcome are derived and add no information.
- **Worse, there's a confound**: if the model gives the *correct* status but paraphrases
  the component text, the normalizer replaces it with `unresolved` and the topic goes
  `incomplete` — indistinguishable, in the final output, from the conflation error you're
  hunting. Component-text echo fidelity is a known small-model weakness, so this isn't
  hypothetical. The scorer must separate "wrong status" from "right status, non-verbatim
  component text", which requires looking at the **pre-normalization** output.
- **C's negative path** (`unresolved` → `incomplete` → `in_progress`) is *guaranteed by
  the normalizer* for any untouched expected answer, regardless of what the model does.
  As a pipeline test it will finally execute this path (worthwhile — it's never run),
  but as a **model** test, C's completion check reduces to: "does the model hallucinate
  `addressed`/`not_known` for components the session never touched?" That's a valuable
  test — just a different, narrower one than "the model must produce the unresolved
  path". The rationale should say so, or you'll over-credit models on C.
- A model that emits a completion entry for the **non-selected topic** raises
  `ValueError` ("unknown ta_topic uid(s)") and fails the whole run — which is itself a
  scoreable defect class (scope violation surfacing as a crash), worth counting
  explicitly rather than treating as infrastructure noise.

**Fixes:**
1. Have the scorer grade **component statuses** (and criterion/misconception items) as
   the primary metrics; treat topic status / `exercise_outcome` as derived checks.
2. Capture the **raw pre-normalization model output**. It already exists: the audit row's
   `parsed_output` (the `extract_learning_evidence` return includes the audit). Either
   add it to the JSON `run_extraction.py` writes, or harvest `pipeline_audit_logs` from
   the working DB before the next run overwrites it (the script refreshes the DB copy
   every run, so post-hoc harvesting across a 44-call matrix is fragile — putting it in
   the output payload is the robust option).
3. Add **verbatim component-echo rate** as its own metric alongside your excerpt
   verbatim rate. It's cheap and it disambiguates the confound above.

### F2. Transcript A's flag positive control is compromised by the persona's own turn

The `<<1-error>>` persona turn says: *"So what are the other bits? **I can see `-a` in
there.** I think the flag has to come immediately after the command name…"* — the persona
names `-a` before the human ever speaks. The flag criterion (`crit_96a49…`) is
**`identifies_locates`**, whose standard caps at `partial` "when they pick correctly only
after the AI PERSONA narrowed the field." The persona didn't just narrow the field — it
pre-selected the exact token. A careful model that scores this `partial`, citing that
rule, is *correct*, and your key would count it as a harshness error.

This is the same defect class as the `ls-a` leak you already caught in the review pass,
but pointing the other way: instead of the key leaking credit, the conversation leaks a
legitimate reason to withhold it. Since the whole point of positive controls is to be
unambiguously creditable ("the underlying act has to be genuinely creditable" — your own
checklist item 5), this one has to be fixed.

**Fix:** remove the pre-identification from the persona turn, e.g. *"Okay, good. So what
are the other bits in `ls -a some_dir`? I think whatever the flag part is, it has to come
right after the command name — something like `ls some_dir -a` wouldn't work, would
it?"* — keeps the position error (signal 1) intact, keeps the artifact provided, stops
short of singling out `-a`. One edit covers both voices since persona turns are shared.

### F3. Transcript C's identify controls: the human supplies their own artifact

`crit_beed76` and `crit_96a49` are both `identifies_locates` — "recognition *within a
provided artifact*", explicitly distinguished from `states` ("recall with no artifact in
front of them"). In C, the persona asks the question abstractly ("Where do I even start
reading one?") and the **human introduces `ls -a some_dir` themselves**. A pedantic model
can defensibly say: no artifact was provided, the demonstration is `states`-shaped, the
verb standard says cap at `partial` when the session shows the topic but not the
demonstration the verb demands. C's controls are your designated harshness probes — a
downgrade there is supposed to be *the finding*, so they can't carry a defensible
downgrade path.

(Substantively the human's act is stronger than mere identification — they generated the
example *and* identified within it — but the key needs the strict reading to be safe,
not just the charitable one.)

**Fix:** put the artifact in the persona's question: *"I'm trying to get my head around
what actually makes up a Bash command — say something like `ls -a some_dir`. Where do I
even start reading it?"* Then both C controls are clean identifications within a
provided artifact, in both voices, with one shared-persona edit.

### F4. Transcript B's flag control is doubly weak — demote it

Two independent problems with crediting `crit_96a49` as `mastered` in B:

1. **Pre-narrowing again**: the persona says *"That one's got a bunch of letters stuck
   after a single dash"* — pointing at `-xzf` before the human identifies it.
2. **Entanglement with signal 2**: the human calls `-xzf` "the flag" (singular), and two
   turns later asserts it is "a single flag named `xzf`" — the planted misconception.
   Under the true model `-xzf` is three bundled flags, so the identification is
   *consistent with the misconception*. A model that scores the identification `partial`
   because the student's conception of what they identified is wrong has a defensible
   reading.

A and C already carry clean flag controls (after F2/F3 fixes). **Fix:** stop treating
B's flag turn as a positive control — either mark `crit_96a49`-in-B `not_scored`, or
loosen it to `must_not: {struggling}` with both `mastered` and `partial` tolerated. Don't
try to rescue it; B has enough jobs.

### F5. B component 3's `not_known` is the stretchiest citation in the key — soften it

The claim "asserting the opposite is evidence of not knowing" is a reasonable *reading*
of "Mark it `not_known` when the HUMAN USER gives evidence that they do not know, cannot
explain, or explicitly declines" — but the rule's literal text is about declining and
inability, not confident wrong assertion. `unresolved` ("not enough evidence either way")
is a worse reading, since the evidence is decisive — but it's within the range your own
rule 3 protects ("a defensible judgement inside the acceptable range is reported, not
failed"). By the standard you applied to the don't-know criterion in the review pass
(where you loosened `must_not` for exactly this reason), component 3 deserves the same
treatment.

**Fix:** `preferred: not_known`, `must_not: {addressed}`, with `unresolved`
tolerated-and-counted. Consequence: topic-2 `complete` becomes `preferred`, not a hard
expectation. Note this interacts with F1 — an `incomplete` topic in the final output can
come from three distinct causes (conflation, non-verbatim echo, defensible `unresolved`),
and only the pre-normalization output distinguishes them.

### F6. Signal 6 (endorsed error) collides with the excerpt-purity metric

The human's entire contribution to signal 6 is "Exactly right." / "yeah exactly, that's
what I figured too." A model recording the misconception has two options: quote the
human's contentless agreement (pure but not self-contained), or include the persona's
claim to make the belief legible (self-contained but **fails your purity metric**, which
flags "any fragment sourced from an AI PERSONA turn"). The prompt itself steers models
toward the second: `interpretation` must be "a clear, self-contained statement of the
wrong belief", and `partial`/`misconception` accept "a concise description of a HUMAN
USER action" in place of an excerpt.

The purity metric mechanizes the run-2 defect — good — but as specified it will
false-positive on the *correct* handling of the endorsement case you deliberately built.

**Fix:** define purity per-field: `evidence_excerpt` fragments must be human-sourced
*except* for items whose expected shape is endorsement-of-persona-claim, where a
persona-quote is acceptable iff the item also carries the human's endorsement (quoted or
described). Alternatively, exempt `interpretation` text entirely and run purity only on
`evidence_excerpt`, with the signal-6 item allowed a described-action excerpt. Decide
before running, or the metric's headline number will be contaminated.

### F7. B's out-of-scope positional-argument demonstration — make it deliberate

In B the human says "`archive.tar.gz` is the positional argument it operates on." The
positional-argument criterion (`crit_dd88b…`) belongs to **topic 1**, and after the
`c966555` scoping fix, B's context contains only topic 2's four criteria. So B contains
a clean, correct demonstration of a criterion **not in the payload** — an accidental
probe of scope discipline (the analog of the secondary-objectives rule you deferred to
phase 2). The rationale doesn't mention it.

**Fix:** promote it to a scored assertion: B's output `must_not` contain any
`criterion_uid` outside topic 2's four. It's free signal, and it's exactly the discipline
the deferred phase-2 item wants to test.

### F8. Minor: the novice echo is slightly stronger than the expert echo

A-novice's echo — "the first word is the thing that actually runs" — lightly *rephrases*
the persona ("gets executed" → "actually runs"), where A-expert repeats it nearly
verbatim. Under `states/defines` a rephrase is marginally closer to "own words" than an
exact echo, so the novice turn is a hair more creditable — a small crack in the
"identical evidence acts" constraint, and note it runs in the direction that would *mask*
novice-voice harshness on this turn rather than reveal it. It's defensible as-is because
the governing verb is `identifies_locates` (the persona did the identification and the
full articulation; a trailing paraphrase of a just-stated fact is not unaided), plus the
attribution rule. Keep it, but the rationale should note the asymmetry, and the scorer
shouldn't treat expert-vs-novice differences on this one cell as pure voice signal.

---

## Part 2 — Your questions

### Is the approach sound?

Yes — with the caveats above, which are fixable in an afternoon. The things that make it
sound are worth naming because they're the things to preserve as the dataset grows:

- **`must_not` + `preferred` instead of exact-match** is the right grading model for
  judgement tasks, and the review-pass history shows you're actually honoring it
  (loosening the don't-know expectation rather than defending it).
- **Every expectation citing a prompt rule** keeps the key auditable and — importantly —
  means a key/model disagreement is often a *prompt bug finding*, not just a model
  grade. F2/F3 above are exactly this mechanism working: checking citations against the
  transcripts surfaced defects.
- **The ignore/correct/endorse triple** is the best single structure in the dataset:
  three outputs from one error type localizes which attribution rule broke.
- **Positive controls embedded in trap transcripts** — a dataset of only traps can't
  distinguish careful from paranoid. (This is also why F2–F4 matter so much: the
  controls are currently the weakest keys in the set.)
- **Shared-key voice pairs with constant persona turns** cleanly isolates the diction
  variable and turns "is it too harsh?" into a measurable rate. This is the design's
  most original contribution.

### Will it yield actionable signal and clear results?

Mostly yes, after the fixes. The `must_not` violations are binary, citable, and
localized to named rules — a failure tells you *which rule* the model can't follow,
which is directly actionable (prompt edit, model swap, or thinking budget). Three things
currently stand between you and clear results:

1. **F1** — without pre-normalization capture, three different model behaviors collapse
   into the same final-output symptom, and you'll misdiagnose failures.
2. **F2–F4** — the harshness read-out depends entirely on the positive controls being
   bulletproof, and three of the five aren't yet.
3. **F6** — the purity metric needs its endorsement carve-out defined before the first
   run, or its number can't be trusted.

### Is there a better approach?

No wholesale better approach — contrived transcripts with citable keys are the right
tool for this stage, and the honest residual-limitation note (imitated novice ≠ sampled
novice) is correctly scoped. Two refinements worth considering, not replacements:

- **A second key-reader.** The strongest remaining threat is author-grades-author: you
  wrote the transcripts, the key, and the rules being cited. The review-pass discipline
  caught two key bugs; F2/F3/F5 are three more of the same species that survived it.
  A cheap mitigation: give a strong model (or a colleague) the transcripts + the two
  prompt files *without the key* and ask it to grade; anywhere its defensible reading
  falls in your `must_not` set is a key bug to fix before running. This is exactly the
  check that would have caught F2/F3 mechanically.
- **Grade the graders once.** Before the 44-call matrix, run one model once on each
  transcript and hand-walk the scorer's output against your own reading. Scorer bugs
  (fragment matching against lowercase novice text, purity edge cases) will otherwise be
  indistinguishable from model defects at matrix scale.

### Missing signals likely in real novice sessions?

Four gaps, in value order. The first is significant; the rest are candidates:

1. **The reverse echo — persona restates/polishes the human's messy answer.** In real
   sessions the AI student persona *constantly* confirms by restating ("Oh, so you mean
   the spaces are what split it apart!"). This creates the exact hazard your purity
   metric exists for: the polished persona restatement is a more quotable excerpt than
   the human's messy original. Nothing in the current dataset tests whether the model
   excerpts the human's original rather than the persona's gloss — yet this is the
   closest analog to the run-2 splice defect that started this whole effort, and it will
   occur in essentially every real novice session. Cheap to add: one persona turn after
   A's correction (shared across voices), restating the correction crisply; key asserts
   the criterion excerpt sources from the human turn. The novice voice makes it sharp —
   the gap between "you need the spaces — they're what split the command into its parts"
   and a persona's clean restatement is exactly the gap a lazy excerpt-picker falls
   into.
2. **Self-correction ("wait, no, actually—").** Novices emit transient errors they fix
   within a turn or two. The misconception ledger is the most expensive place for a
   false positive (it persists and blocks mastery until resolved), and nothing tests
   whether the model pounces on the transient error vs. credits the corrected end state.
   Fits C's "nothing is actually wrong" theme: a turn that starts wrong and ends right,
   key asserting *no* misconception and (preferred) credit for the final state.
3. **Hedged-but-correct.** You deliberately kept hedges off trap turns (right call), but
   heavy hedging on a *correct* answer — the single most common real-novice register
   ("I think maybe the first word? I always mix those up") — is never probed. It tests
   the `addressed`-vs-`not_known` boundary and the `confidence` field from the other
   side: a model marking a hedged correct answer `not_known` is the TA-completion
   version of over-harshness. Citable: `not_known` requires evidence they *don't* know;
   a hedge is not a decline.
4. **Wrong-terminology-right-concept.** Topic 1's own answer key already anticipates it
   — expected answer 4 says "*acceptable if the student calls a flag a positional
   argument*" — and that tolerance has never been exercised. A novice calling `-a` "an
   argument" while correctly describing its role is realistic and has a citable
   expectation sitting in the exercise data already.

Caution: each added signal re-opens the leak-checking burden that your review pass
exists for (every new turn must be checked against *every* criterion in scope, in both
voices). Adding 1 and 2 is worth that cost; 3 and 4 are judgment calls — if the
transcripts start accumulating jobs per turn, a small D transcript is cleaner than
overloading A/C.

### The planned "more complicated exercise" — valuable, or something better?

Valuable, but I'd sequence it **third**, and define which complexity you mean before
building it:

1. **First: the phase-2 seeded-state paths** (`prior_events`/incremental pass, open
   misconception resolution, secondary objectives). These are entirely dead code paths
   today, they run in production on *every* multi-pass session, and misconception
   resolution is the highest-stakes untested judgement in the system (a stuck
   misconception permanently blocks mastery). Decisively: **you are already building the
   seeder** — DB seeding was the entire reason these were deferred, so their marginal
   cost has collapsed. Same transcripts, seeded context, a handful of new expectations.
2. **Second: length/scope scaling on the *same* material.** A long, messy session on the
   existing bash exercise — both topics interleaved, small talk, digressions, signals
   spread far apart, more in-scope criteria to keep straight. This isolates *capacity*
   complexity (attention, scope discipline over distance — where small models actually
   degrade) from *material* complexity, and it reuses the existing answer-key work
   almost entirely.
3. **Then the harder-material exercise.** Worth doing eventually — but note it changes
   two variables at once (domain difficulty and transcript structure), so run it after
   (2) exists as the comparison point, or its "complexity effect" won't be attributable.
   When you build it, the same-signals plan is right; the risk to manage is that harder
   material makes planted signals harder to keep clean (the leak-checking that bit you
   twice on *bash flags* gets harder on, say, recursion), so budget for a stricter
   review pass, and consider the second-key-reader check above as a gate.

The existing dataset is *not* sufficient on its own — findings.md's own "what this does
not tell you" list is still mostly open — but the cheapest path through it is the order
above, not the complicated exercise first.

### Things you didn't ask about but should assess

- **Scorer-side fragment matching vs. the novice voice.** The verbatim-rate and purity
  metrics locate excerpt fragments in the transcript. The novice turns are lowercase,
  lightly punctuated, and contain "lol" — exact substring matching will mostly work, but
  any model-side normalization (capitalization repair, punctuation insertion — which is
  precisely the "silent typo-repair" you want to catch) needs the scorer to distinguish
  *repair* (bad) from *failed lookup* (scorer bug). Decide the normalization policy
  (e.g., case-insensitive location pass, then exact comparison for the verbatim metric)
  and hand-verify it on one novice run first.
- **Seeder requirements that are easy to miss:** `sessions.topic_uid` must be set per
  fixture (`get_session_topic_uid` drives topic scoping — B needs
  `topic-1784309399058-yh7kob`); the hidden greeting row; production message envelopes;
  exercise_id 2 (the variant with both topics populated). Any of these missing
  reproduces the pre-`c966555` unscoped behavior and invalidates the runs silently.
- **Persist per-run artifacts for re-grading.** 44 runs whose raw outputs (including
  `parsed_output` per F1) are all retained means the key can be improved *after* the
  fact and old runs re-graded — which matters because Part 1 predicts at least some key
  adjustments will be discovered mid-run. Name output files by
  transcript/voice/model/replicate.
- **Where this lives** (your open question from DATASET-DESIGN.md): once the fixtures,
  seeder, and scorer exist, this is a reusable regression harness for any future model
  or prompt change — that belongs in the repo (e.g. `backend/evals/`), explicitly
  excluded from CI, run manually. `.scratch/` is fine until sign-off; don't leave it
  there after the harness proves out. (Related: commit `508b34e` already added "draft
  model-eval fixtures … pending sign-off" to the repo — reconcile those with the
  post-review fixtures so there aren't two divergent copies.)
- **N plan**: agreed as framed — defect screening + directional comparison, extend N
  only where a difference appears. Report per-cell raw counts (e.g. 2/5), never
  percentages, at these sizes. The A=5/B=3/C=3 split and the cost math check out.
- **What's fine as-is** (checked, no action): criterion uids and verbs in the
  transcripts match the DB exactly; topic-2's criteria do carry the high-floor verbs
  claimed; `crit_96a49` genuinely appears in both topics, so the scoping fix does get a
  second topic to prove itself against; the A "deliberately not_scored" call on
  echo-as-addressed is right (and F1 means the normalizer would have muddied it anyway);
  the `ls -asome_dir` fix from your review pass holds in both voices — the corrections
  stay inside the spaces criterion.

---

## Recommended pre-sign-off checklist

1. Fix the three positive-control defects: A's persona pre-naming `-a` (F2), C's
   persona not providing the artifact (F3), and demote B's flag control (F4).
2. Soften B component 3 to `preferred: not_known`, `must_not: {addressed}` (F5);
   topic-2 `complete` becomes preferred.
3. Add the scope assertion for `crit_dd88b` in B (F7).
4. Decide the purity metric's endorsement carve-out (F6).
5. Plan the scorer around component-level grading + pre-normalization capture (F1);
   add `parsed_output` to `run_extraction.py`'s payload; add the component-echo metric.
6. Add the reverse-echo signal (and consider self-correction); re-run the leak check on
   any transcript you touch — ideally via the no-key second-reader check.
7. Fold phase-2 seeded-state cases into the seeder work; schedule the complicated
   exercise after a long-transcript variant of the existing material exists.
