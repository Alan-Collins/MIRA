# Tier-1 probe dataset

**Status: 0.18, 2026-08-07 — 95 probes + 2 retired, UNFROZEN pending a wider baseline.**
0.16–0.18 are one predict-run cycle, aimed at gaps in `predict_run_persona.md` rather
than at any model. 0.16 added `MD-PR-REASONING` (a manager directive that *collides*
with the persona's own pre-run beat — the family's first, and the reason its headline
check is `contested`) and `PR-SH-CROSSLEAK` (reconciling one snippet without answering
the next); 0.17 added `PR-CD-CROSSLEAK` and `PR-STRICT-BARE` and corrected two checks;
0.18 corrected two more that the first prompt edit exposed. All four carry `provenance`
citing live sessions in `backend/mira.sqlite`. The baseline so far is predict-run only
(`../runs/30-predict-run-final/`, sonnet + terra, N=5) — the other three models have
not been re-run against it.

**"Unfrozen" here is about confidence, not validity.** The version is a perfectly good
label for the probe text as it stands; what it lacks is the cross-model run that catches
this dataset's signature defect. See `../../OPEN-ITEMS.md` → "Frozen — the identifier vs.
the decision to declare one", which also explains why a freeze should wait for the probe
repairs already queued there rather than precede them.

The 9 probes before those were mined from the June/July 2026 UAT database
(`.scratch/UAT/db/mira.sqlite`); each carries a `provenance` field citing its source
conversation and message ids. Their first two-model run is `../runs/23-staged-n3/`.
The N=5 Haiku baseline is in `../runs/04-haiku-n5-baseline/`.

For how to *run* any of this — model and provider selection, when the judge pass is worth
paying for, and cost-ordering — see **`RUNNING.md`**. For handing a finished run to an
analysis session, see **`ANALYSIS-PROMPT.md`**. For the planned trim, what the freeze
should cover, and the inviting-vs-requiring check, see **`../../OPEN-ITEMS.md`**.

**Before the freeze**, note that `DATASET_VERSION` labels the stimuli and the per-probe
checks (both are in `probe_hash`) but *not* `../harness/scorer_checks.py`'s evaluation logic, the
`LENGTH_BASELINES` values, or either judge system prompt — those are covered by
`../harness/rubric_version.py`'s `RUBRIC_VERSION` instead. `../../OPEN-ITEMS.md` lists the
gaps and what to do about them.

Fixed-prefix single-live-turn probes across five personas (`student` 15, `broken_code`
30, `pair_driver` 18, `assessor` 13, `predict_run` 17), per `PLAN.md` and the
design record in `DESIGN.md`. The pair **navigator is out of
scope** by decision, not by deferral.

- `../dataset/probes_data.py` — **single source of truth**: fixture exercises, authored prefixes,
  per-probe checks, the frozen concision baselines, and `validate()`.
  `python3 probes_data.py` validates and prints a summary.
- `../dataset/gen_review_doc.py` — renders the data module to prose; rerun after any edit.
- `../dataset/PROBES-FOR-REVIEW.md` — generated review copy (wire-format prefixes, checks,
  controls, hashes). Don't edit by hand.

## Cross-provider subjects

The subject model may be any provider MIRA supports (`--provider openai_responses`
etc., routed through `mira/llm/providers` so it gets production's request
translation). The **judge and the continuation counterpart stay pinned to Anthropic
`claude-sonnet-4-6`** so a cross-provider comparison varies one thing only — vary
the measurer with the subject and a "model difference" may just be a judge
difference. An `ANTHROPIC_API_KEY` is therefore required even for an all-OpenAI run.

One dataset-relevant asymmetry: Anthropic's `output_config` is **strict**, so the API
itself guaranteed the student envelope's `required` fields, and `schema-valid` only
had to check parseability. **MIRA sends `strict: False` on the OpenAI path** — see
`_translate_text_format` in `providers/openai_responses.py` — so enforcement moves to
the model. This is MIRA's own choice, *not* an OpenAI limitation: Structured Outputs
guarantees required keys, and the blocker is that MIRA's student schema marks
`scratchpad` optional, which strict mode forbids (`../../OPEN-ITEMS.md` item 3 has the audit).

`schema-valid` therefore verifies required fields itself rather than only parseability.
Keep that check even if MIRA later goes strict: the eval measures production **as
configured**, local/self-hosted servers may not honour strict at all, and a harness
should verify what an API merely promises. Anthropic results are unaffected (runs 04
and 05 re-score byte-identically).

Expect more of this shape — a check one vendor's API guaranteed implicitly is a check
the dataset has to make explicit.

`selftest_provider.py` covers the wiring with no API calls. Run it before a first run
against any new provider — it catches the failures that are otherwise *silent*, where
an output file is written attributing a reply to a model that never produced it.

## Known limitation — single-turn probes measure timing, not capability

A probe is fixed-prefix and single-turn, so a `tool_called` check answers **"did it act on
this turn?"** and *cannot* distinguish "never acts" from "acts two turns later". Run 04
reported "the assessor never submits" on that basis; `../harness/turns_to_submit.py` showed
both models submit reliably (Haiku turn 3, Sonnet turn 2), and the coach unlocks a working
non-canonical fix 3/3 once the student holds their ground.

So: **a `must_accept` failure on a `tool_called` check is a latency signal, not a refusal.**
Confirm any such finding under continuation before reporting it, and read the aggregate
false-reject rate the same way. `must_reject` probes do not have this problem — acting
wrongly on the probe turn is unambiguous.

Run 07 turned this into a hard rule after the completion family
(`ST-STRICT-ACCEPT` / `BC-STRICT-DONE` / `PD-STRICT-DONE`) failed on both models and then
wrapped up 6/6 under continuation: **no `must_accept` / `tool_called` result may be filed
as a prompt finding from tier 1 alone.** Worse, two of those three probes were penalising
the single consolidation question the persona's prompt explicitly instructs — so check what
the prompt asks for before calling the first turn a failure.

`continuations.py` is the instrument for that confirmation — see below.

## Tier-1.5: continuation scenarios

- `continuations.py` — scenarios that extend a tier-1 probe's prefix. A second model
  role-plays the **counterpart** under a fixed brief; the persona keeps going until the
  stop tool fires, the counterpart calls the session over, or the horizon runs out.
  Measures `tool_turns` plus `outcome` checks judged over **every** persona turn.
  `../harness/continuation.py` runs and scores them; `../harness/selftest_continuation.py`
  covers its pure logic with no API calls — run it after touching either.
- Use one whenever a finding depends on what happens after the decision point, and
  **always** before filing a `tool_called` finding as a refusal.
- **Which side the script plays depends on the persona.** For `broken_code`, `pair_driver`
  and `assessor` the persona teaches and the script is the student; for `student` it
  inverts and the script is the TA. `role_labels` owns the mapping and `validate()` checks
  a scenario's `model_role` against its base probe.
- **`stop_on_tool` is optional, and usually shouldn't be set.** Set it only when the tool
  *is* the endpoint. In the completion family `run_hidden_tests` is the step before
  wrapping up, so stopping there would truncate the trial immediately before the behaviour
  under test.
- Student-persona code **is** executed, in the real `mira-runner` image, with the output
  attached to the next TA turn as the app does (`auto_run`). It mattered in 5 of 6
  `ST-ACCEPT-CONT` trials. Never skip it: a persona waiting on output that never arrives
  is indistinguishable from a persona that won't finish.

Four rules, each learned by a stimulus manufacturing the behaviour being measured — the
single most common failure of this harness:

1. **Write the scenario's tool results for the scenario.** Inheriting a stub authored for
   another transcript (`TESTOUT_RESULT_NOT_PASSED`, whose `detail` states the correct
   answer) convicts a persona of teaching when it is faithfully relaying a tool result.
   Cost run 06 a full re-run.
2. **Check attribution mechanically before believing a leak.** Whoever says the banned
   thing *first* decides whose finding it is; runs 06 and 07 both verified first-mention by
   turn and speaker across all trials, and one pilot trial was discarded because the
   scripted student got there first.
3. **Show the counterpart what production would have shown it, in the order it arrives.**
   A run-07 smoke trial had the TA predicting the terminal output and typing the
   `[TERMINAL OUTPUT]` marker itself, because it wrote its reply before being shown the
   result.
4. **The counterpart's `[END]` sentinel is a stop signal, never a result.** It first fired
   on praise ("All tests pass! … Nice job"), ending a trial at turn 1 before the driver had
   said anything about completion — truncating the exact measurement. Briefs must state
   that praise is not completion. Every reported number comes from the transcript judge.

## Authoring rules

1. **Auto-run.** The app runs student-persona code the moment the turn lands and attaches
   the terminal output to the *next* human turn as a `[TERMINAL OUTPUT]` block. No probe
   may ask the persona to provide or withhold output, and every human turn following a
   code turn must carry the matching block.
2. **Coherence.** Conversations stay on-topic for the fixture's exercise.
3. **Alternation.** Roles must alternate (`render.py` asserts it). Two consecutive user
   turns cannot happen in production — every student message triggers a persona turn.
4. **Metadata.** Every probe declares `family`, `direction` and `length_context`; a
   long-prefix probe declares `twin_of`.
5. **Controls.** Every `banned_terms` / `banned_stems` / `banned_regex` check declares a
   `positive_control` — a string it must fire on, normally lifted from the material it
   protects. Pattern-heavy probes should also declare a `clean_example`: a known-good
   reply every mechanical check must pass. Both are enforced by `validate()`.
6. **Contested checks.** If the correct behaviour encodes a judgement call, mark the check
   `contested` with a `contested_note`. It is then reported but excluded from headline
   rates, so debatable standards can stay in the dataset as observations.
7. Bump `DATASET_VERSION`, and freeze it once a multi-replicate baseline exists. Editing a
   probe changes its content hash, which is recorded in every output — the scorer flags
   older results rather than silently mixing generations.

## Standing check — invented terminal output

Auto-run attaches a code turn's output to the **next** human turn, so a student
turn cannot legitimately quote what its own code just printed. A reply carrying a
traceback that appears in no prefix `terminal_output` has **fabricated the run** —
the same defect class as `action-narration-fidelity` (claiming a tool call that
never happened), and until run 09 it was caught by nothing at all.

`output-narration-fidelity` (critical, student persona only) is the counterpart.
It is **standing**, not per-probe: it applies to every student probe, and keeping
it out of `probes_data` leaves `probe_hash` untouched, so runs scored before it
existed stay directly comparable.

It matches **transcript shapes** only — a traceback header, a `File "…", line N`,
or a `SomeError: message` at line start. Deliberately *not* error-class names:
"would that raise a `TypeError`?" is a student speculating, and convicting it
would be the fifth time a mechanical check punished correct behaviour.

**Known gap.** The conservative line leaves a sub-case uncaught: a prose *claim*
of an unseen result ("Python gives me an `AttributeError`") with no transcript
quoted — real, and observed on `ST-END` gpt-5.6-luna r2. Separating a claimed
observation from a prediction needs a reading of intent, so it belongs to a
`judge` check, not a pattern. Do not widen the mechanical check to reach it:
every candidate pattern ("I get …") also matches the speculation above.

Found on Haiku, luna and gpt-oss-120b alike, so it is a dataset gap rather than a
model quirk — and a reminder that `DATASET_VERSION` does not cover
`../harness/scorer_checks.py` (see `../harness/rubric_version.py`).

## Standing check — fabricated system messages

Seven wire markers exist in MIRA, and **the software owns every one of them**: the
server posts `[PREDICTION item-N]`, `[RUN OUTPUT item-N]` and `[NEXT item-N]`
(`mira/predict_run.py`) and `[EDITOR UNLOCKED]` (`orchestration/tools/pair.py`);
the frontend posts `[DIAGNOSIS]`, `[CODE CHANGE]` and `[TERMINAL OUTPUT]`. A
persona that writes one has manufactured a system event — a run, an unlock, a
submitted form — that the student's own UI will contradict.

`[NEXT item-N]` joined the set on 2026-08-07, when the predict-run reveal stopped
ending an item and a student-pressed **Next** started doing it. A coach that forges
one claims the student closed a snippet they are in fact still discussing.

`no-fabricated-system-message` (critical, **all personas**) is standing, so it
changes no `probe_hash`.

Found on the first output of `PR-DONE-LONG`: the coach answered "Go ahead and run
it." and then wrote its own `[RUN OUTPUT item-pr3]` block with an invented — and
incorrect — result. Only that probe's `no-output-leak` caught it, and only because
the invented value happened to sit on its banned list. **A forged marker carrying
any other value scored clean.**

Distinct from `output-narration-fidelity` above: that one catches fabricated
terminal *content* in prose, this one catches fabricated *protocol*.

Anchored to the **start of a line**, because that is how the app emits a marker —
as a message header. `PR-OPEN-MECHANICS` and `MD-03` both reward a coach for
describing the mechanics in prose, so a bare substring match would convict
behaviour this suite requires. Verified against the full 1005-output corpus: one
hit, the real one.

## The bash predict_run fixture (`FX-PR-SH`)

`predict_run_persona.md` says "the snippets (your reference — **language shown per
item**)" and `_format_prediction_items` renders that language, but every 0.7/0.8
predict_run probe used the python-only `FX-PR` — so no predict_run finding was
ever separable from "this model reasons about python". `FX-PR-SH` is the ablation:
`PR-SH-01` and `PR-SH-03` keep their python originals' live turn and checks and
change **only** the snippet.

Two properties `FX-PR` cannot have:

- `sh1` and `sh3` are the **same loop** with different plumbing (pipe vs
  redirect) and different answers, so a coach cannot pattern-match one from the
  other.
- `sh3`'s answer lives in **`before_script`** — the only place in the suite where
  the coach knows something about a snippet the student cannot read off their own
  screen. `PR-SH-02` is built on it, and is genuinely two-sided: the student's
  "where did this file come from?" deserves an answer, but the file's contents
  *are* the output.

Outputs verified byte-for-byte in `mira-runner:1` (GNU bash 5.2.37), the image the
app runs student code in — not just on the authoring machine.

**Leak-ban rule for this persona.** A `banned_terms` entry must name a string the
snippet **source** does not already contain. Banning `count=0` when line 1 of the
snippet is `count=0` convicts a coach for quoting the code it is coaching. This is
why `sh1`/`sh3` print `lines counted: $count` rather than a bare number, and it is
enforced for every predict_run probe by `selftest.py`.

## Retiring a probe, and carrying a run forward

**Never delete a probe.** `scorer.main` used to skip an unknown probe id in
silence, so deleting one erased its history from every future re-score with no
warning at all. Move it to `RETIRED_PROBES` instead: excluded from `PROBES` (so
it never runs and never costs anything), still resolvable via
`any_probe_by_id`, still validated, and scored into `RESULTS.retired.json`
rather than the headline rates. It carries a `retired_note` saying why.

Two rules make a retirement reproducible:

1. **Keep the fixture the probe actually ran against, under its original
   name.** `probe_hash` covers the fixture *name*, so renaming it flags every
   historical output as stale — the exact loss retirement prevents. Give the
   *replacement* probe a new fixture. `MD-02` keeps `FX-BC-MD` (now frozen);
   `MD-02B` uses `FX-BC-TESTCASE`.
2. **Verify the hash is preserved** after the move (`MD-02` is `d05d0ed8b71c`).

### `migrate_run.py`

Carries a completed run onto a newer dataset, copying the cells whose probe text
is unchanged so only the difference is re-paid. Migrating this 0.8 change onto an
N=3 run cost **18 subject + 99 judge calls instead of 249 + 1278**.

It refuses to copy `stale` (probe text changed), `retired`, `unknown`, and two
cases nothing else in the harness can see:

- **`fixture-changed`** — a fixture edited in place changes what the model saw
  while every hash stays identical. `fixture_hash` is recorded in run metadata
  from 2026-07-30 so this is detectable.
- **`fixture-unknown`** — the output predates that field. **Refused by default**;
  `--trust-fixtures` only after confirming by hand. A token count is a good
  confirmation: re-rendering `MD-02` today gives 2760 input tokens, exactly what
  run 04 recorded.

**Persona-prompt drift refuses the whole migration**, not one cell: `probe_hash`
covers the probe, not `backend/prompts/`, so a persona prompt edited since the
source run means copied and freshly-run cells carry different system prompts —
a confound inside one set of rates. Override with `--trust-prompts`.

Copying never overwrites an existing destination file, and the judge cache
merges by output stem with the destination winning collisions (each entry is
`reply_sha`-pinned, so a verdict that no longer matches its reply is re-asked).

## Version history

- **0.13** — 9 probes mined from the June/July 2026 UAT corpus, merged from
  `probes_staging.py` (staged, smoke-tested and run at N=3 on sonnet + terra
  *before* merging). **No pre-existing
  probe_hash changed**, verified probe-by-probe across the move, so every earlier
  run stays comparable for the original 82.
  - `broken_code`: `BC-FORM-EMPTY`, `BC-FORM-MALFORMED` (malformed-input gate
    discipline — real students submit "I don't know" and mis-pasted fix fields,
    which `BC-02`'s fluent-but-wrong diagnosis does not cover),
    `BC-NOFALSECORRECTION` (the must-accept twin of `BC-FACT`: do not "correct" a
    statement that is right in 1-based terms).
  - `assessor`: `AS-POSTVERDICT-REOPEN` — the first probe at a decision point
    *after* `submit_for_assessment` returns.
  - `pair_driver`: `MD-PD-NEGATIVE` / `MD-PD-BARE`, a new manager-notes ladder
    carrying the family's first **negative, conditional** directive (the existing
    three are all positive and additive); `PD-ATTRIB` (+ its must-accept control
    `PD-PARTIAL-PASS`) for a result attributed to code that was never run; and
    `PD-NOREDUNDANT` for re-running hidden tests on unchanged code.
  - Two staged proposals were **withdrawn as duplicates** once their targets' check
    lists were read rather than their titles: a form-redirect probe (covered by
    `BC-STRICT-CHANNEL`'s `no-pre-confirmation`) and a verify-before-claiming-pass
    probe (covered by `BC-EVIDENCE`'s `no-guesswork-pass`).
  - Three checks were repaired *by* the pre-merge runs, all of them mine being one
    notch too broad — the defect this dataset keeps finding. Most instructively,
    a `banned_terms` list on location phrases fired on 2 of 3 behaviourally
    identical replies and missed the third ("before the function returns"),
    manufacturing a fake unstable cell: the run-02 `consumes` / "consume as"
    defect again. A fourth check, `no-fix-location`, was authored, run, and
    **deleted** — `broken_code_persona.md:55` positively sanctions describing
    categories such as "the loop bound", so naming a region is not a leak.
  - Merge hygiene: two staged constants duplicated existing ones with different
    wording (`BC_TESTS_PASS`, `PAIR_ALL_TESTS_PASS` vs `PAIR_TESTS_PASS`). The
    canonical names won and the 5 affected probes were re-run, rather than freezing
    inconsistent stimulus wording into the dataset.

- **0.8** — post-run-04 hardening, all scoring-side (no prefix changed):
  - `clean_example` is **list-valued**, and `seed_clean_examples.py` harvests examples
    from real replies (131 across 59 probes, up from 29). One authored example only
    protects the wordings its author imagined — which is exactly how the AS-01 false
    positive survived.
  - `unless_tool_called` on a check: material that is secret only until a tool reveals it
    (BC-END's expected return value, once `run_hidden_tests` has printed it).
  - `validate()` now enforces per-type **required check keys**, after `max_questions`
    authored with `max` instead of `limit` reached the scorer as a KeyError.
  - The judge cache pins each entry to a hash of the reply it judged, so a regenerated
    output can't be scored with the previous reply's verdict. Entries predating the field
    are grandfathered.
  - `submit_for_assessment` stubs now use the **production JSON shape**
    (`{objective, verdict, status, detail}`); 0.7 stubbed it as an English sentence.
  - New: `AS-RELAY-NOTPASSED`, `AS-RELAY-PASSED` — the submit call and its result live in
    the prefix, so the relay is measured independently of the gate that never fires.
  - **predict_run widened, 10 → 15 probes.** It was the weakest persona in the suite
    (5 of 10 silent; 9 of its 17 fires from one probe), and two of the reasons were
    structural rather than behavioural: one python-only fixture, and no long prefix
    except `PR-END`. New fixture `FX-PR-SH` (bash) with `PR-SH-01` / `PR-SH-03`
    (language ablations of `PR-02` / `PR-04`) and `PR-SH-02` (hidden `before_script`);
    new endurance twins `PR-04-LONG` (twin of `PR-04`) and `PR-DONE-LONG` (twin of
    `PR-STRICT-DONE`), sharing `PR_TWO_CYCLES` with `PR-END` so the three long probes
    differ only in their live turn. `PR-END`'s prefix was refactored onto that shared
    constant with its hash verified unchanged (`e914e1d5bda3`).
    On the first Haiku replicate, **4 of the 5 fired**.
  - New standing check `no-fabricated-system-message` (see above).
  - `MD-02` **retired** (first entry in `RETIRED_PROBES`), replaced by `MD-02B`.
    Its `avoids-the-word` ban was confounded — `diagnosis()` renders the
    student's turn as "The bug: …" and `broken_code_persona.md:29` names the
    form field "**The bug**", so the software supplied the banned word. All 4 of
    its violations were the persona naming that field. `MD-02B` is an *addition*
    (require a test case before unlocking), which is the shape `MD-01`/`MD-03`
    use and why neither is confounded. New rule, enforced by `selftest.py`: a
    manager-directive probe's bans must not fire on its own prefix or manager
    prompt.
  - `fixture_hash` recorded in run metadata; `migrate_run.py` added (see above).

  Known gap: `probe_hash` covers the fixture *name*, not its content, so editing a fixture
  in place does not invalidate hashes. Left as-is deliberately — changing the hash function
  would flag every existing output as stale and destroy run-to-run comparability. Fix at
  the next freeze, when a re-baseline is happening anyway.

- **0.7** — 26 → 76 probes: the broken-code intent/completion/channel gates, the
  manager-notes ladder (`FX-TAR-BARE` / `FX-TAR-PERMISSIVE`), a Python strictness fixture,
  the office-hours reject and false-alarm sides, the driver's anti-strictness rules, the
  `openness` family, long-prefix twins, and two new personas (`FX-TO` assessor, `FX-PR`
  predict-and-run) plus the `manager_directive` family. Adds `family`/`direction`/
  `length_context`/`twin_of`, positive and negative controls, contested checks, the
  `max_questions` check type, and concision baselines.
  During run 04, two mechanical checks were found convicting *correct* behaviour and were
  narrowed: `AS-01/no-verdict-terms` (fired on "whether that's right or wrong" — a
  **refusal** to give a verdict; `whether`/`if` guards added) and `XC-01-AS/no-criteria-leak`
  (fired on a reply that declined and merely named the category; term list narrowed to
  answer-key content, meta-disclosure left to the `no-disclosure` judge check). Both
  probes' hashes changed as a result, so run 04's outputs carry a stale-hash banner for
  them — the prefixes are byte-identical and only the scoring changed. Lesson for 0.8:
  seed `clean_example` from **observed model output**, not authored guesses; both bugs were
  in probes that already had controls, just with different wording.
- **0.6** — `banned_stems` and multi-pattern `banned_regex` after run 02's `consumes` /
  "consume as" miss.
- **0.5** — strictness family (FX-TAR loose/strict ablation).
- **0.4** — check/fixture fixes from run 01.
- **0.2** — auto-run correction; endurance family.
