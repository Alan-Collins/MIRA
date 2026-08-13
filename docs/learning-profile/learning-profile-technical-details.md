# MIRA Learning Profile — Data Structure Reference

This documents the "learning profile": the aggregated, per-student picture of what a
student has demonstrated across all their sessions. It is **not** a single stored JSON
blob. It is *derived* from an immutable event ledger and materialised into a few derived
tables, then assembled on demand into several differently-shaped JSON payloads depending
on the consumer (mentor, student "My Skills" view, manager analytics, data export).

There are three layers:

1. **Source of truth** — `learning_evidence_events` (append-only ledger) +
   `student_learning_notes` (off-rubric notes ledger).
2. **Derived state** — `student_objective_states` + `student_criterion_states`
   (deterministic roll-ups of the ledger, recomputed by `LearningStateService`).
3. **Assembled payloads** — JSON returned to each consumer (learning brief, objectives
   overview, My Skills view, export files).

Statuses used everywhere:
`not_observed`, `insufficient_evidence`, `struggling`, `misconception`, `partial`,
`mastered` (rank 0,0,1,1,2,3 — see `state_service._status_rank`). The objective-level
"untouched" label is a presentation synonym for "no derived state row exists".

---

## Layer 1 — Source of truth (immutable ledgers)

### `learning_evidence_events` — one observation of student performance

Append-only. Never updated (`update_event_status` raises). The summarizer pipeline (and
mentor/assessor tools) write these after a session; everything else is derived from them.

```jsonc
{
  // ---- identity / FK scoping ----
  "id": 412,                      // int PK; ordering tiebreaker in derivation
  "event_uid": "ev_a1b2c3",       // stable external id; targeted by resolves_event_uid
  "user_id": 7,                   // FK users.id — the student
  "course_run_id": 3,             // FK course_runs.id; NULL for free-floating signal
  "objective_id": 88,             // FK course_objectives.id; NULL = not tied to an LO
  "criterion_id": 211,            // FK objective_mastery_criteria.id; NULL only for a
                                  //   misconception (objective-level). A NULL-criterion
                                  //   objective_evidence row is ignored by the roll-up.
  "exercise_id": 51,              // FK exercises.id; the exercise the session was about
  "conv_id": "office_hours-...",  // session that produced this evidence
  "session_id": "sess_...",       // session UID

  // ---- the observation itself ----
  "status": "mastered",           // one of: mastered | partial | struggling |
                                  //   misconception | misconception_resolved |
                                  //   not_observed | insufficient_evidence
                                  // (misconception / misconception_resolved are the
                                  //  separate "ledger" path; see rollup notes below)
  "evidence_kind": "code",        // free-text category of evidence (code, dialogue, test, ...)
  "evidence_excerpt": "...",      // verbatim snippet of student work that justifies status
  "interpretation": "...",        // grader's natural-language reasoning; for a misconception
                                  //   this is the description of the wrong belief
  "confidence": "high",           // low | medium | high, set from observable evidence
                                  //   properties (verbatim/self-sufficient = high). Used by
                                  //   ONE derivation rule: the regression veto — a
                                  //   struggling/misconception only regresses an already-
                                  //   `mastered` stream when confidence == high (below
                                  //   mastery, confidence is ignored). See "regression veto".

  // ---- misconception ledger linkage ----
  "resolves_event_uid": "ev_x9",  // when status == misconception_resolved, the event_uid of
                                  //   the misconception this clears; else NULL

  // ---- provenance ----
  "source_json": {                // arbitrary JSON; notable keys:
    "assistance_context": "mentor_popup",   // "mentor_popup" | "mentor_standalone" => this was
                                            //   a SCAFFOLDED (assisted) demonstration; such a
                                            //   "mastered" event is capped at "partial" in
                                            //   derivation (cannot grant unassisted mastery)
    "objective_slug": "loops-basics"        // used by popup-evidence queries
  },
  "created_at": "2026-06-20T14:03:00Z"      // chronological ordering key for derivation
}
```

- **Defined in:** `storage/evidence_repository.py` (`LearningEvidenceEvent`), schema
  `learning_evidence_events`.
- **Written by:** `summarization/summarizer.py` (post-session pipeline), mentor/assessor tools.
- **Consumed by:** `LearningStateService` (to derive state), mentor `get_recent_learning_evidence`
  tool, manager analytics, export (`learning_profile/evidence_events.json`).

### `student_learning_notes` — off-rubric durable signal

First-class home for signal that does not map onto a single objective criterion.

```jsonc
{
  "id": 9,
  "note_uid": "note_...",
  "user_id": 7,
  "course_run_id": 3,             // any scope level may be NULL
  "module_id": null,
  "objective_id": null,
  "criterion_id": null,
  "kind": "anchor",               // anchor | misconception | open_thread
                                  //   anchor      = durable learner fact ("knows Rust"),
                                  //                 usually course-run scoped
                                  //   misconception = belief gap (but the event ledger is the
                                  //                 authoritative misconception source, not this)
                                  //   open_thread = loose end the rubric doesn't capture
  "body": "Student has prior Rust experience",
  "evidence_excerpt": "...",      // optional supporting snippet
  "status": "active",             // active | resolved
  "conv_id": "...",
  "session_id": "...",
  "source_json": { },
  "created_at": "...",
  "updated_at": "..."
}
```

- **Defined in:** `evidence_repository.py` (`StudentLearningNote`), schema `student_learning_notes`.
- **Consumed by:** mentor `get_objectives_overview` (`learning_notes` array — active anchors +
  open threads; open misconceptions are added there from the *event* ledger, not from notes).

---

## Layer 2 — Derived state (deterministic roll-ups)

Recomputed by `LearningStateService.derive_for_student` from the ledger. Upserted; these
are caches, fully reproducible from Layer 1.

### `student_criterion_states` — per mastery-criterion (the finest rubric ledger)

```jsonc
{
  "user_id": 7,
  "course_run_id": 3,
  "objective_id": 88,             // denormalized for grouping/joins
  "criterion_id": 211,            // PK is (user_id, course_run_id, criterion_id)
  "current_status": "mastered",   // derived from this criterion's events via derive_objective
  "trend": "stable",              // direction of the latest change; one of
                                  //   unknown | new | improving | declining |
                                  //   regression | stable (see "How trend is computed")
  "latest_evidence_event_id": 412,// the event that set the current state
  "mastered_at": "2026-06-20T...",// first/most-recent time mastery was reached (NULL if not)
  "regressed_at": null,           // set when misconception/struggling followed mastery
  "pending_unassisted": false,    // true when this `partial` was a mentor-assisted mastery
                                  //   capped pending an unassisted re-demonstration
  "updated_at": "2026-06-21T..."
}
```

### `student_objective_states` — per learning objective (rolled up from criteria)

Same shape minus `criterion_id`; PK `(user_id, course_run_id, objective_id)`. Its
`current_status` is the deterministic roll-up of the objective's criterion states, with the
misconception ledger overlaid on top. Every objective has at least one mastery criterion
(enforced at authoring time), so the objective is always scored from its criteria — evidence
not tagged to a current criterion is ignored, never holistically scored. See
`_derive_objective_with_criteria` / `_rollup_status`.

```jsonc
{
  "user_id": 7,
  "course_run_id": 3,
  "objective_id": 88,
  "current_status": "partial",
  "trend": "improving",          // see "How trend is computed"
  "latest_evidence_event_id": 412,
  "mastered_at": null,            // only non-null when current_status == mastered
  "regressed_at": null,           // non-null only on a misconception/struggling state
                                  //   that followed prior mastery (a regression)
  "pending_unassisted": false,    // true when >=1 criterion is a capped mentor-assisted
                                  //   mastery pending an unassisted re-demonstration
  "updated_at": "2026-06-21T..."
}
```

- **Defined in:** `evidence_repository.py` (`StudentObjectiveState`, `StudentCriterionState`),
  schema `student_objective_states`, `student_criterion_states`.
- **Produced by:** `learning/state_service.py` `LearningStateService`.
- **Consumed by:** learning brief, objectives overview / My Skills view, manager analytics,
  export (`learning_profile/profile.md`).

### Supporting catalog tables (the rubric definition, not student data)

- `course_objectives` — id, slug, label, description, module_id, `practice_excluded`, status.
- `objective_mastery_criteria` — id, objective_id, `position`, `label`, `verb`. All
  criteria are visible everywhere (My Skills, live personas, test-out assessor). `verb` is
  a structured enum chosen at authoring time (`states_defines`, `writes_implements`,
  `predicts_traces`, `identifies_locates`,
  `interprets`, `distinguishes_chooses`, `explains_justifies`, `debugs_corrects`, or the
  `literal` fallback); it fixes the evidence floor the grader applies and is passed to every
  consumer (grader context, drafter, mentor `create_exercise` fit check) rather than being
  re-derived from the label prose. The single source of truth is `mira.course.verbs`.

---

## Layer 3 — Assembled JSON payloads (per consumer)

### 3a. Learning brief — `LearningStateService.learning_brief`

Prioritised summary the **mentor** reads (also previewed at course setup). Sorted by
`trend` (regression/declining first — see "How trend is computed"), capped to `limit`
(default 6).

```jsonc
{
  "user_id": 7,
  "generated_at": "2026-06-27T...",
  "states": [                      // each = a StudentObjectiveState enriched with labels
    {
      "objective_id": 88,
      "course_run_id": 3,
      "current_status": "partial",
      "trend": "improving",            // partial rose from below; a partial is never
                                       //   `declining`/`regression` (it can't fall from mastered)
      "latest_evidence_event_id": 412,
      "mastered_at": null,
      "regressed_at": null,            // only set on a misconception/struggling state
                                       //   that followed prior mastery
      "pending_unassisted": false,     // capped mentor-assisted mastery, if true; rendered in
                                       //   format_learning_brief as "needs an unassisted demonstration"
      "updated_at": "...",
      "objective_slug": "loops-basics",      // joined from course_objectives
      "objective_label": "Basic loops",
      "objective_description": "..."
    }
  ],
  "omitted_state_count": 2          // lower-priority states beyond the cap
}
```

- **Consumed by:** mentor handler (`orchestration/handlers/mentor.py` injects a
  `<current_learning_brief>` block) and the `get_student_learning_brief` mentor tool.
- `format_learning_brief` renders the same data as plain text for the prompt.

### 3b. Objectives overview / My Skills — `mentor_tools.get_objectives_overview` and `objectives_view.get_student_objectives_view`

The objective map for a run. Both variants expose every criterion's label + state; the
student "My Skills" variant groups by module and the mentor variant is flat.

```jsonc
{
  "course_run": { "slug": "cs101-sp26", "title": "CS101 Spring 26" },
  "optout_enabled": true,                  // student view only
  "modules": [                             // student view: grouped into module sections
    {
      "module": { "id": 4, "slug": "m1", "title": "Module 1" },  // null = "General"
      "objectives": [
        {
          "objective": { "slug": "loops-basics", "label": "...", "description": "..." },
          "student_state": "partial",      // current_status, or "untouched" if no state row
          "targeting_exercises": [
            { "exercise_id": 51, "title": "...", "kind": "pair",
              "student_completed": true }  // has the student done an exercise targeting this LO
          ],
          "objective_id": 88,              // student view: present (needed to launch test-out)
          "can_test_out": true,            // student view: false once mastered
          "language": "python",            // derived code language for a coded test-out, or null
          "opted_out": false,              // student dismissed this objective
          "criteria": [                    // every criterion's label + state
            { "label": "Writes a for-loop", "position": 1, "student_state": "mastered" }
          ]
        }
      ]
    }
  ],
  // mentor variant only (flat, not grouped):
  "objectives": [ /* same objective shape */ ],
  "learning_notes": [                      // mentor variant only
    { "kind": "anchor", "body": "knows Rust", "objective_slug": null },
    { "kind": "misconception", "body": "...", "objective_slug": "loops-basics" }
                                           // open misconceptions pulled from the EVENT ledger
  ]
}
```

- **Consumed by:** mentor `get_objectives_overview` tool; student-facing My Skills view
  (`frontend/src/views/ObjectivesView.tsx`) via `objectives_view.get_student_objectives_view`.

### 3c. Manager analytics — `manager/analytics_service.py`

Cohort-level aggregation computed deterministically from the same Layer 1/2 tables (no
manager-only LLM pass). Shapes are mirrored in `frontend/src/views/reporting/types.ts`:
`ObjectiveStatusRow`, `ObjectiveDistributionRow` (mastered/partial/misconception/...
counts per objective), `ObjectiveMisconceptionRow` (open vs resolved counts),
`CriterionCounts`, `ExerciseCriterionScore`, `CriterionBottleneck`, etc.

- **Consumed by:** manager Reporting view (`MasteryGrid.tsx`, `ReportingView.tsx`).

### 3d. Data export — `export/builder.py` `_write_learning_profile`

Two files per student in the export ZIP:
- `learning_profile/profile.md` — human-readable per-objective state grouped by course
  run (status, trend, mastered-at, last-updated), ordered
  misconception→struggling→partial→mastered→untouched.
- `learning_profile/evidence_events.json` — the raw Layer-1 events (the rows the markdown
  renders from), each with status, evidence_kind, excerpt, interpretation, confidence,
  objective slug/label, conv/session ids, and parsed `source`.

### 3e. Objective history (debug) — `LearningStateService.objective_history`

Per-objective drill-down for a manager debug panel: the objective row, its derived state,
the full ordered `events`, and the `transitions` list (each event's
from_status→to_status + rationale produced by the state machine).

- **Consumed by:** manager objective-debug panel (`ObjectiveDebugPayload` in
  `reporting/types.ts`).

---

## Derivation pipeline (how Layer 2 is built from Layer 1)

`LearningStateService.derive_for_student`:

1. Group events by `(course_run_id, objective_id)`.
2. For each objective: split off the **misconception ledger**
   (`misconception` / `misconception_resolved` events) from the **base events**.
3. Base events: derive each criterion's state from the events tagged to it with
   `derive_objective`, persist `student_criterion_states`, then roll the criterion states
   (untouched criteria = `not_observed`) up with `_rollup_status`. Every objective has
   criteria (enforced at authoring time); any event **not** tagged to a current criterion
   is ignored — there is no holistic, rubric-less objective scoring.
4. Overlay the misconception ledger (`_apply_misconception_override`): any **open**
   (unresolved) misconception forces objective status to `misconception`.
5. Upsert `student_objective_states`.

`derive_objective` is the core per-stream state machine. Events are sorted by
`(created_at, id)` and replayed in order: `not_observed`/`insufficient_evidence` are
ignored; popup-assisted `mastered` is capped at `partial`. Once a stream reaches
`mastered`, mastery is **sticky** — only contradictory evidence (`misconception` or
`struggling`, the `REGRESSION_STATUSES`) regresses it, while a later `partial` is retained
as confirmation (trend `stable`). Below `mastered`, the latest meaningful event wins
regardless of confidence.

**Regression veto (confidence floor on regressions).** Mastery is the loudest signal in the
system, so a *single* low-/medium-confidence contradiction is not allowed to unseat it. When a
`struggling`/`misconception` event lands on an already-`mastered` stream, it regresses the
stream **only when its `confidence == "high"`**; a weaker contradiction is retained in the
ledger (untouched) but does not move derived state — a transition is still recorded with an
explicit "contradiction below confidence floor — mastery retained" rationale (this feeds the
manager debug panel). Confidence changes derivation **only here**: below mastery it is ignored,
and the objective-level misconception-ledger overlay (`_apply_misconception_override`) is
unaffected — an open misconception still forces the objective to `misconception` regardless of
confidence (a separate tracked workstream, `.scratch/misconceptions_handling.md`).

**`pending_unassisted` (guided-mastery cap flag).** When a criterion's current `partial` was
set by a mentor-assisted `mastered` demonstration capped by `_is_popup_assisted`, the derived
criterion state carries `pending_unassisted = true`; an unassisted `mastered` (which promotes
to `mastered`) or any plain non-assisted update clears it. An objective carries the flag when
≥1 of its criteria does. It is surfaced to the student (My Skills row: "shown with help —
demonstrate it solo to lock it in"), the mentor (learning brief note "needs an unassisted
demonstration"; `pending_unassisted` per criterion in `get_objectives_overview`), and prompts
the play of offering an unassisted rep (targeted exercise / test-out).

---

## How `trend` is computed

Every derived state (per criterion and per objective) carries a `trend` alongside
`current_status`. It answers "which way did this last move?", computed by one uniform rule
(`_progress_trend`) so the same situation always yields the same value — for a single
criterion stream and for the objective roll-up alike.

`trend` is the **direction of the most recent change**, found by comparing the status now
against the status immediately before the latest meaningful event (for the objective
roll-up, the roll-up recomputed with that event excluded). Statuses are ranked
`not_observed`/`insufficient_evidence` = 0, `struggling`/`misconception` = 1, `partial` = 2,
`mastered` = 3. It is a one-step direction, not an average over the whole history, and
`confidence` never affects it.

| `trend` | When it is assigned |
|---|---|
| `unknown` | No meaningful signal yet — `current_status` is `not_observed`. |
| `new` | The first meaningful observation; there is no prior state to compare against. |
| `improving` | The status rose vs. the prior state (e.g. `struggling` → `partial`). |
| `declining` | The status fell vs. the prior state **without** having reached mastery (e.g. `partial` → `struggling`). |
| `regression` | The status fell **from `mastered`** — the contradictory-after-mastery case (`mastered` → `misconception`/`struggling`). Distinguished from `declining` because consumers act on it specifically. |
| `stable` | The status is unchanged, including a re-confirmed `mastered` and a `partial` retained after mastery. |

Because mastery is sticky and `partial` cannot fall from `mastered`, a `partial` state only
ever carries `new`, `improving`, or `stable` — never `declining`/`regression`. A first-ever
`struggling` observation is `new` (not `improving`), and a re-confirmed `mastered` is
`stable` (not `improving`).

**Who uses `trend`:**

- **Mentor learning brief** — `trend` is the primary sort key, ordered most-actionable
  first (`TREND_PRIORITY`: `regression` < `declining` < `stable` < `improving` < `new` <
  `unknown`), so slipping objectives surface at the top of the capped list. Both mentor
  personas receive the brief; they read the value as plain English (no separate vocabulary
  definition is given in the prompt).
- **Manager analytics** — `regression_cases` are the rows whose `trend` is `regression`;
  `students_needing_follow_up` is `trend == regression` **or** a current status of
  `misconception`/`struggling`/`partial`. Also shown as a plain label in the Reporting and
  Course-config views.
- **Data export** — rendered per objective in `learning_profile/profile.md` as `(trend: …)`.

---

## Label definitions — what observation yields each status

These are the rules the **summarizer LLM** applies when scoring a criterion. Source:
`backend/prompts/pipeline_workers/extract_learning_evidence.md`, which injects the shared
verb → evidence-floor standards from `backend/prompts/shared/verb_evidence_standards.md` —
that fragment is the **canonical** source; the rows below restate it. The evidence floor
is set by the criterion's structured `verb` field (not the wording of the label): the
grader applies the **stored verb**, which fixes what kind of HUMAN USER demonstration
counts. The eight verb classes and the `literal` fallback each set the `mastered` bar and
its `partial` cap:

| Status | What the student showed |
|---|---|
| `mastered` | Independent demonstration meeting the criterion verb's full bar: articulated a definition in their *own* words (states / defines); authored their *own* working code, including modifying/extending working code to a new spec (writes / implements); stated an outcome *before* it was revealed (predicts / traces); singled out the correct element in a provided artifact, *unprompted and unaided* (identifies / locates); gave an own-words reading of output/data/an error they did *not* produce, *before* the persona glossed it (interprets); made the correct choice *with* a grounded justification (distinguishes / chooses); gave the causal *why/mechanism* (explains / justifies); fixed an error *and* named its cause (debugs / corrects). For a verb outside this vocabulary (the `literal` fallback), produced exactly the named behavior as written. Never granted from AI-PERSONA statements, pasted/trivially-edited persona code, or hidden-test passes alone. |
| `partial` | Engaged with the topic and showed *relevant* knowledge but fell short of the verb's bar: selected a correct option without articulating (states / defines), trivially edited persona-supplied code incl. **navigator-mode** directing the AI to write it (writes / implements), stated the right outcome *after* seeing output (predicts / traces), pointed to the element only after the persona narrowed the field or named the region not the element (identifies / locates), restated fragments of the output without its meaning (interprets), made a correct choice without the real reason (distinguishes / chooses), restated *what* happens without *why* (explains / justifies), fixed by trial-and-error without diagnosis (debugs / corrects), or engaged the named behavior without fully producing it as written (`literal` fallback). A **weaker/incomplete positive — not** evidence of lost skill. |
| `struggling` | A clear HUMAN USER excerpt/action showing they do not yet understand the topic or are actively having difficulty with it (distinct from `partial`'s "engaged but incomplete"). |
| `misconception` | A specific, *observed* incorrect belief in the student's reasoning. **Not** scored in `objective_evidence` — it has its own ledger (separate event with `status=misconception`). Persists across sessions; blocks objective mastery until explicitly resolved. |
| `misconception_resolved` | The student demonstrated *this pass* that they no longer hold a previously-open misconception (one clear correct demonstration suffices). Carries the resolved misconception's id in `resolves_event_uid`. |
| `not_observed` | The objective/criterion was *targeted* but the session did not touch it. (For a criterion the session simply didn't reach, the LLM emits nothing — absence ⇒ not yet observed.) Never downgrades derived state. |
| `insufficient_evidence` | The session touched the objective but produced too little HUMAN USER signal to judge. Preferred over guessing. Never downgrades derived state. |

Guided demonstrations: in a `mentor_standalone` chat (or a `mentor_popup`), a `mastered`-level
demonstration that was *scaffolded* by the AI in the same exchange is flagged `guided: true`
by the LLM. MIRA records it but **caps it at `partial`** in derivation until the student shows
it unassisted (`_is_popup_assisted` / `assistance_context`). The capped state is not silent: the
derived criterion/objective carries `pending_unassisted = true` (see "`pending_unassisted`"
above), which surfaces to the student and mentor as an explicit prompt to re-demonstrate the
skill solo, and is cleared by the next unassisted `mastered`.

---

## Field authorship — AI pipeline worker vs MIRA code

For each stored object, which fields come from the **summarizer LLM** (`extract_learning_evidence.md`
structured output) vs. which are filled in by **MIRA code** (`summarization/summarizer.py` +
repositories). This matters for trust/debugging: LLM fields are judgements that can be wrong;
code fields are deterministic bookkeeping.

### `learning_evidence_events`

| Field | Written by | Notes |
|---|---|---|
| `status`, `evidence_kind`, `evidence_excerpt`, `interpretation`, `confidence` | **LLM** | The judgement itself. `confidence` is used by derivation only for the regression veto (a low-/medium-confidence `struggling`/`misconception` cannot regress an already-`mastered` stream); ignored below mastery. |
| `objective_slug` (→ resolved to `objective_id`) | **LLM** picks slug; **code** resolves to `objective_id` | LLM must use an exact slug from the supplied objective lists. |
| `criterion_uid` (→ resolved to `criterion_id`) | **LLM** picks uid; **code** resolves to `criterion_id` | Always a real criterion for `objective_evidence`; `null` only for a misconception. A `null`-criterion `objective_evidence` row is ignored by the roll-up. |
| `guided` (→ `source_json.assistance_context`) | **LLM** sets `guided`; **code** maps it | Code combines `guided` + `session_kind` into `mentor_popup`/`mentor_standalone` (`_assistance_context`). |
| `resolves_event_uid` | **LLM** supplies `misconception_id`; **code** stores it | Only on `misconception_resolved` events. |
| `event_uid` | **code** | `f"ev_{uuid4().hex}"`. |
| `id`, `created_at` | **code** | DB autoincrement + insertion timestamp. |
| `user_id`, `course_run_id`, `exercise_id`, `conv_id`, `session_id` | **code** | Session/context bookkeeping; not the LLM's to decide. |
| `source_json` (envelope) | **code** assembles | Echoes LLM `objective_slug`/`criterion_uid` plus code-derived `assistance_context`, pipeline name, audit id. |

### `student_learning_notes` (anchors / open threads / misconception notes)

| Field | Written by |
|---|---|
| `kind`, `body`, `evidence_excerpt` | **LLM** (anchors/open_threads/freeform from the extraction) |
| `note_uid`, scope FKs, `status`, `conv_id`, `session_id`, `source_json`, timestamps | **code** |

### `student_objective_states` and `student_criterion_states` (Layer 2)

**100% MIRA code** — every field is computed deterministically by `LearningStateService` from
the event ledger (`current_status`, `trend`, `latest_evidence_event_id`, `mastered_at`,
`regressed_at`, `updated_at`). The LLM never writes derived state; it only emits the Layer-1
events these are rolled up from.

### Layer-3 assembled payloads (learning brief, objectives overview, My Skills, export, analytics)

**100% MIRA code.** These are projections/joins over Layers 1–2 (e.g. objective labels joined
from `course_objectives`, `can_test_out` computed from `current_status`, manager count
aggregations). No field is authored by an LLM at assembly time. The only LLM-authored content
that flows through is the per-event `evidence_excerpt`/`interpretation`/`status` surfaced in the
export's `evidence_events.json` and the objective-history debug view.
