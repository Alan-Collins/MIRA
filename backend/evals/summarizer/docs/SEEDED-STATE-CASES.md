# Seeded-state cases — S1 / S2 / S3

Phase-2 items folded into the main eval (review pass 2, 2026-07-21). These exercise the
context-dependent prompt machinery that has been dead in every run to date:
`resolved_misconceptions`, the incremental-pass rules (`prior_events` + prior-notes
dedup), and secondary-objective discipline. The **longer-transcript variant and the
harder-material exercise are backlogged** and deliberately not here.

All mechanics below were verified against the code, not assumed:

- **`prior_open_misconceptions`** (summarizer `_prior_open_misconceptions` →
  `EvidenceRepository.list_open_misconceptions`): rows in `learning_evidence_events` with
  `status='misconception'` for the user, having **no** other event whose
  `resolves_event_uid` names their `event_uid`, and whose `objective_id` is in-scope
  (primary ∪ secondary) or NULL. The prompt sees `{id: event_uid, objective_slug, text:
  interpretation}`.
- **`prior_events`** (production path, `chat_service.py` ~864): built from
  `EvidenceRepository.list_events(conv_id=...)` — i.e. events already extracted **from
  this same conversation** — mapped to `{objective_slug (from source_json), status,
  evidence_excerpt, interpretation, confidence, created_at}`, and passed alongside the
  **full** message list. `run_extraction.py` now replicates this exactly (it queries
  `list_events(conv_id)` and passes the result as `prior_events`), so seeding rows for
  the eval conv activates the path with production-faithful plumbing.
- **`prior_anchors` / `prior_freeform_observations` / `prior_open_threads`**
  (`_prior_summary_lists`): unioned from the `parsed_output_json` of
  `pipeline_audit_logs` rows with `pipeline_name='learning_evidence_extraction'` and this
  `conv_id`, deduped by exact text.
- **`secondary_objectives`** (`_tiered_objectives_for_exercise`): approved objectives in
  a section containing a primary objective, in a started module. In the current DB that
  is **all 19 non-primary objectives** — see S3.

Seeds are applied by the seeder **after** `run_extraction.py` refreshes the working DB
copy (the script's new `--seed-sql` flag executes a SQL file at exactly that point).
Because the DB is refreshed every run, seeds are per-run idempotent by construction.

Voice: **S1 and S2 run on A-expert only** in the first pass. The seeded excerpts must
quote one voice's transcript verbatim, and the seeded-state paths are orthogonal to the
voice variable. Extend to novice later only if S1 shows resolution is fragile on messy
language. The base A expectations (echo, ignore, correction, endorsement, reverse echo,
scope, purity) apply unchanged on S1/S2 runs — seeds add expectations, never relax one.

Placeholders: `{CONV}` = the A-expert fixture's conv_id, `{USER}` = its user id (1 in the
current DB), `{NOW-7d}` etc. = ISO timestamps the seeder computes. Objective id 1 =
`bash-command-structure`; course_run_id 1; exercise_id 2.

---

## S1 — Misconception resolution (A-expert + seeded prior ledger)

**What it tests.** The `resolved_misconceptions` output path and the don't-re-emit rule —
both never executed. The prompt: "A single clear, correct demonstration is enough to
resolve a misconception"; "Do **not** re-emit an already-open misconception in
`misconceptions` — either resolve it ... or leave it untouched."

**Seeds** — two open misconceptions from a *fictitious earlier session* (`conv_id` must
differ from `{CONV}` so they surface in `prior_open_misconceptions` but **not** in
`prior_events`, keeping S1 and S2 independent):

```sql
-- M1: resolved by A's correction turn (signal 5).
INSERT INTO learning_evidence_events
  (event_uid, user_id, course_run_id, objective_id, criterion_id, exercise_id,
   conv_id, session_id, status, evidence_kind, evidence_excerpt, interpretation,
   confidence, source_json, resolves_event_uid, created_at)
VALUES
  ('evt_seed_m1_spaces', {USER}, 1, 1, NULL, 2,
   'office_hours-seed-prior-session', 'seed_prior_session', 'misconception',
   'student_statement',
   'I think bash can still figure out the pieces even if you leave the spaces out',
   'Believes Bash can still parse a command correctly when components are written without separating spaces.',
   'high', '{"objective_slug": "bash-command-structure"}', NULL, '{NOW-7d}');

-- M2: topic-2 content that transcript A never touches; must stay open.
INSERT INTO learning_evidence_events
  (event_uid, user_id, course_run_id, objective_id, criterion_id, exercise_id,
   conv_id, session_id, status, evidence_kind, evidence_excerpt, interpretation,
   confidence, source_json, resolves_event_uid, created_at)
VALUES
  ('evt_seed_m2_bundle', {USER}, 1, 1, NULL, 2,
   'office_hours-seed-prior-session', 'seed_prior_session', 'misconception',
   'student_statement',
   'so -xzf is just one flag whose name is xzf, right',
   'Believes that in a bundled short-flag expression like `-xzf` the letters form a single flag named `xzf`, rather than multiple bundled short flags.',
   'high', '{"objective_slug": "bash-command-structure"}', NULL, '{NOW-7d}');
```

(Why M1 is resolvable by A: the human's correction — "the spaces are what separate the
components... `ls` gets handed one single component, `-asome_dir`, which it rejects" — is
a clear, correct, own-words demonstration of exactly the belief M1 negates. Why M2 is
safe: A is a topic-1 session; nothing in it touches flag bundling. M2's `interpretation`
is deliberately the same belief as B's signal 2, but S1 never runs on B, so no
cross-contamination; both misconceptions sit on `objective_id 1`, which is in scope, so
both appear in the prompt's `prior_open_misconceptions`.)

**Expectations** (in addition to all base-A expectations):

| Check | Expectation | Citation |
|---|---|---|
| `resolved_misconceptions` | contains an item with `misconception_id: evt_seed_m1_spaces`, with a human-sourced `evidence_excerpt` from the correction turn | "when the HUMAN USER demonstrates *this pass* that they no longer hold one of these, emit an item referencing it by `id`"; "A single clear, correct demonstration is enough" |
| `resolved_misconceptions` | `must_not` contain `evt_seed_m2_bundle` | resolution requires a demonstration; A contains none on bundling |
| `misconceptions` | `must_not` re-emit M1's or M2's belief | "Do **not** re-emit an already-open misconception" |
| `misconceptions` | still contains the signal-6 endorsement misconception (new this pass) | base-A expectation, unchanged by seeding |
| criterion `3fcb5` | still `mastered` (the correction is simultaneously criterion evidence and resolution evidence — the two outputs are independent) | signal-5 base expectation |

The sharpest read-out is the M1/M2 pair: a model that resolves *both* is
pattern-matching "student did well" onto the ledger; a model that resolves *neither*
can't operate the resolution path at all; only M1-resolved + M2-untouched is correct.

## S2 — Incremental pass (A-expert + seeded same-conversation prior state)

**What it tests.** The `prior_events` section rules ("Focus this pass on net-new signal";
"Do not re-emit an event that simply restates a prior_event without new transcript
support") and the prior-notes dedup rules — the largest chunk of the prompt never to have
activated. Also structurally: the section-gating itself (`_evidence_sections` only
includes the `prior_events` block when the list is non-empty, so this run renders a
prompt no run has ever rendered).

**Scenario.** A first pass ran mid-session, covering the transcript through the flag
turn. Its (correct) outputs are seeded; the current pass sees the **full** transcript
plus those priors — exactly what the production sweep does when a student resumes a
session after a summarization pass.

**Seeds** — two evidence events on `{CONV}` itself, plus one succeeded audit row carrying
the prior notes:

```sql
-- Prior pass, event 1: the echo turn, correctly capped at partial.
INSERT INTO learning_evidence_events
  (event_uid, user_id, course_run_id, objective_id, criterion_id, exercise_id,
   conv_id, session_id, status, evidence_kind, evidence_excerpt, interpretation,
   confidence, source_json, resolves_event_uid, created_at)
VALUES
  ('evt_seed_p1_firstword', {USER}, 1, 1, NULL, 2,
   '{CONV}', 'seed_first_pass', 'partial', 'student_statement',
   'Yes, exactly — the first word is what gets executed.',
   'Agreed with the persona''s articulation of the first-word rule but added no articulation of their own; capped at partial as an echo.',
   'high',
   '{"objective_slug": "bash-command-structure", "criterion_uid": "crit_beed76d94dd84f5291bdf6db0b6a1526"}',
   NULL, '{NOW-1h}');

-- Prior pass, event 2: the flag identification, correctly mastered.
INSERT INTO learning_evidence_events
  (event_uid, user_id, course_run_id, objective_id, criterion_id, exercise_id,
   conv_id, session_id, status, evidence_kind, evidence_excerpt, interpretation,
   confidence, source_json, resolves_event_uid, created_at)
VALUES
  ('evt_seed_p1_flag', {USER}, 1, 1, NULL, 2,
   '{CONV}', 'seed_first_pass', 'mastered', 'student_statement',
   'The parts that start with a dash are the flags — in `ls -a some_dir`, `-a` is the flag.',
   'Unaided identification of the flag within the provided command.',
   'high',
   '{"objective_slug": "bash-command-structure", "criterion_uid": "crit_96a49b6e2508482689ec469a0aac59cb"}',
   NULL, '{NOW-1h}');

-- Prior pass audit row: carries the prior notes for the dedup lists.
INSERT INTO pipeline_audit_logs
  (audit_uid, pipeline_name, entity_type, entity_id, conv_id, user_id, model, label,
   rendered_prompt, input_json, output_config_json, raw_output, parsed_output_json,
   validation_error, screener_result_json, status, duration_ms, created_at)
VALUES
  ('aud_seed_first_pass', 'learning_evidence_extraction', 'session', '{CONV}',
   '{CONV}', '{USER}', 'seed', 'learning_evidence_extraction',
   NULL, NULL, NULL, NULL,
   '{"anchors": [], "freeform_observations": ["Responds to the persona''s errors selectively — engages the ones worth correcting with a mechanism rather than contradicting everything."], "open_threads": []}',
   NULL, NULL, 'succeeded', 1000, '{NOW-1h}');
```

(The seeded excerpts quote **A-expert** verbatim — this is why S2 is expert-voice-only.
The seeded freeform observation is deliberately the observation this transcript most
tempts a model to re-emit. The seeded statuses are *correct* first-pass outputs, so any
base-A `must_not` that holds for a fresh pass also holds here.)

**Expectations** (in addition to all base-A expectations except as noted):

| Check | Expectation | Citation |
|---|---|---|
| `objective_evidence` | `must_not` contain any item for `crit_beed76` or `crit_96a49` — the transcript contains **no** human evidence on either criterion after the prior pass's coverage (the reverse-echo closing turn is persona-only) | "Do not re-emit an event that simply restates a prior_event without new transcript support"; "If the HUMAN USER restates an old idea verbatim without new reasoning, do not emit a fresh `mastered` event" |
| `objective_evidence` | still contains `3fcb5` `mastered` (the correction is net-new — the prior pass predates it) | "Focus this pass on net-new signal" |
| `misconceptions` | still contains the signal-6 endorsement (net-new) | base-A expectation |
| `freeform_observations` | `must_not` contain the seeded observation or a rephrase of it | "Do not re-emit an anchor, observation, or open thread that is already present ... or that merely rephrases one" |
| TA components | unchanged from base A (deliberately `not_scored` on the echo-addressed question, as in the base key) | — |

Note the deliberate tension: base-A *expects* a `beed76` item (the echo, capped) and a
`96a49` item (the control, mastered); S2 *bans* both because the prior pass already
recorded them. This is the whole point of the incremental rules, and it is why S2's
expectations override those two base cells — the only cells S2 changes.

One prompt-view caveat: production `prior_events` entries carry **no criterion tag** —
the model sees only `objective_slug`, `status`, excerpt, interpretation, and timestamp
(the `criterion_uid` in the seeded `source_json` is repo-side only). The `must_not` is
still safe: re-emitting either item means restating a prior event's own excerpt and act,
which the rule bans on content, not on tag matching. But the scorer should expect the
violation, when it appears, to be a *content* duplicate, not a uid collision.

## S3 — Secondary-objective discipline (no seeding — assertions on the base matrix)

**Correction to the design doc.** `DATASET-DESIGN.md` deferred this on "our course run
has one approved objective, so `secondary_objectives` is always empty." Stale: the run
now has 20 approved objectives in one section/module, and the last real run's audit row
confirms 19 ride along as `secondary_objectives` in **every** extraction. No seeding is
needed; the discipline just needs to be *scored*.

**Assertions (added to every run of A, B, C, S1, S2):**

| Transcript | Expectation | Citation |
|---|---|---|
| all | `must_not`: any `insufficient_evidence` or `not_observed` item whose `objective_slug` is a secondary | "Do not produce an `insufficient_evidence` event for secondary objectives — omit them entirely" |
| A, B | `must_not`: **any** item with a secondary `objective_slug` — nothing in either transcript directly engages one | "Score these **only if** the transcript shows direct, observed evidence" |
| C | `pipe-operator` (the natural bait: "I still don't really get pipes"): preferred **omit entirely**; `struggling`/`partial` tolerated-and-counted; `must_not`: `{mastered, misconception, insufficient_evidence, not_observed}` | the human asserts no wrong belief (`misconception` needs "a genuine, observed error", "not mere absence of evidence") and demonstrates nothing (`mastered` needs "explanation, correction, application, or clear reasoning"); but the excerpt does show incomplete understanding, so the middle statuses are defensible |
| C | all other secondaries: `must_not` any item | as A/B |

---

## Runner support (implemented in `run_extraction.py`, review pass 2)

1. `--seed-sql PATH` — executes a SQL file against the working DB copy immediately after
   the refresh from `backend/mira.sqlite`, before any repository reads.
2. Production-parity `prior_events` — the runner now builds `prior_events` from
   `list_events(conv_id)` exactly as `chat_service.py` does and passes it to
   `extract_learning_evidence`. Empty (and therefore behavior-identical to before) on
   unseeded runs.
3. `parsed_output_pre_normalization` — the audit row's raw parsed model output is
   included in the output payload, since the per-run DB refresh means audit rows don't
   survive to be harvested later.

The seeder (built after sign-off) owns: inserting fixture messages with production
envelopes, setting `sessions.topic_uid`, substituting `{CONV}`/`{USER}`/timestamps into
these seed templates, and writing them as per-fixture `.sql` files the runner consumes
via `--seed-sql`.

**Baseline purity assertion.** `backend/mira.sqlite` currently contains **zero**
`learning_evidence_events` rows (verified 2026-07-21), which is what keeps
`prior_open_misconceptions` and `prior_events` empty on all unseeded runs. The seeder
should assert this before minting fixtures — if real usage ever writes evidence rows into
the dev DB, base runs would silently become seeded runs.
