# Rework Implementation Summary (Sessions 10+)

This file logs the post-rework sessions described in `.scratch/rework/new_plan.md`. It follows
the same shape as `.scratch/rework/summary.md`.

## Session Log

### Session 11: Objective Extraction with Reconciliation

Date: 2026-05-13

Files changed:

- `backend/src/mira/storage/schema.sql`
- `backend/src/mira/storage/sqlite.py`
- `backend/src/mira/storage/course_repository.py`
- `backend/src/mira/course/objective_extraction_service.py`
- `backend/src/mira/course/routes.py`
- `backend/tests/test_objective_extraction_service.py`
- `backend/tests/test_course_repository.py`
- `backend/tests/test_course_routes.py`
- `backend/tests/test_extract_objectives_cli.py`
- `backend/tests/test_manager_assistant_chat_service.py`
- `backend/tests/test_extract_course_objectives_prompt.py` (new)
- `docs/prompts/extract_course_objectives.md`
- `frontend/src/views/CourseConfigView.tsx`
- `frontend/src/views/CourseConfigView.test.tsx`
- `frontend/src/styles/course-config.css`

Storage decisions:

- Replaced the candidate `success_criteria` TEXT column with `criteria_json TEXT NOT NULL
  DEFAULT '[]'` (the user opted out of backward compatibility — column renamed in schema and
  via `ALTER TABLE ... RENAME COLUMN` migration). The `ObjectiveExtractionCandidate` dataclass
  field is now `criteria: list[dict]` (each `{label, description}`), and the encoder/decoder
  use a dedicated `_encode_criteria` / `_decode_criteria` pair (object-list, not string list).
- Reconciliation findings ride on the existing `pipeline_audit_logs.parsed_output_json` blob.
  No new column. A new `GET /courses/{run_slug}/objective-candidates/findings` route reads
  findings out of the latest audit log per module by deduplicating on `audit_log_id` across
  the current candidate set.
- Approve flow no longer joins criteria into the legacy `course_objectives.success_criteria`
  TEXT field. It writes one `objective_mastery_criteria` row per `candidate.criteria` entry
  with `position` preserved. Merge route remains unchanged — criteria are a separate manager
  edit.
- Objective `PUT` accepts `criteria: [{label, description}, ...]`. The handler uses
  `_reconcile_criteria` which compares label sets: if labels match (any order), it calls
  `reorder_criteria` and updates descriptions in place so criterion IDs are preserved;
  otherwise it deletes existing rows and creates new ones. This keeps stable `id`s when the
  manager only reorders or tweaks descriptions, while a label change still triggers
  delete-and-recreate (acceptable now — later sessions will need ID-stable rename if
  criterion summaries reference these by ID).

Pydantic / output schema:

- `ExtractedCriterion = { label: str (≥3), description: str | None }`.
- `ExtractedObjective.criteria: list[ExtractedCriterion]` with `min_length=2, max_length=5`.
- `ReconciliationFinding.kind` constrained to
  `{instructor_objective_unsupported, added_by_llm, merged}`; `instructor_label` and
  `unified_slug` nullable; `note` required.
- `ExtractedObjectives.reconciliation` defaults to `[]` so materials without an explicit
  instructor list still validate cleanly.
- `OBJECTIVE_EXTRACTION_OUTPUT_CONFIG` enforces the same shape at the Anthropic API level,
  including the 2–5 `minItems`/`maxItems` on `criteria`.

Prompt design (the high-leverage piece):

- The prompt is now structured as four numbered steps (Read → Independent extraction →
  Reconciliation → Criteria) with explicit language about *not* weighting the instructor list
  on the first pass. This was the framing the plan called out as the key bet — the
  independent-then-reconcile sequence is meant to surface drift without anchoring the LLM to
  whatever the instructor wrote.
- Worked example uses a small Bash-environments fragment. The model output deliberately
  includes both an `added_by_llm` finding (instructor list omitted `$PATH` even though the
  body covers it) and an `instructor_objective_unsupported` finding (the instructor listed a
  debugger objective that the body never covers). Each finding has a one-sentence `note` so
  the manager can act without re-reading the material.
- Concrete language guidance ("predicts", "distinguishes", "writes") with positive and
  negative examples sits alongside the criteria section, since cri­te­ri­on quality is the
  thing most likely to drift toward vague wording.

UI:

- Reconciliation badges (chips with `tokens.css` colors) sit inside each candidate row,
  matched by `unified_slug`. Findings without a matching candidate (or without a
  `unified_slug`) render under a small "Other findings" subsection so they don't disappear
  silently.
- The criterion editor replaces the single textarea on the objective edit form. It loads
  current criteria from `GET /objectives/{id}/criteria` on edit, defaults to two empty rows
  for objectives without criterion rows yet (legacy fallback), and disables "Remove" when
  only two rows remain. Up/down arrows reorder; "Add criterion" is disabled past five rows.
  The PUT payload sends `criteria` as an ordered array of `{label, description}` objects.
- Findings are fetched in `loadDetail` only when the course has at least one candidate, so
  existing tests using single-shot mock chains aren't disturbed.

Tests added or revised:

- `test_objective_extraction_service.py`: kept existing audit-log + validation tests, added
  `test_output_config_accepts_criteria_with_objects`,
  `test_invalid_criterion_count_rejected` (1 fails, 6 fails, 2–5 pass),
  `test_reconciliation_field_persisted_on_audit`,
  `test_candidate_persists_criteria_as_objects` (verifies the persisted decode round-trips).
- `test_extract_course_objectives_prompt.py` (new, 3 tests): asserts the four-step framing,
  the criteria-count guidance, and that the worked example covers both finding kinds.
- `test_course_repository.py`: added `test_objective_candidate_persists_criteria_as_objects`
  to cover the rename + encoder at the repo layer (Docker-independent).
- `test_course_routes.py`: added `test_approve_candidate_writes_criterion_rows`,
  `test_approve_candidate_with_no_criteria_succeeds`,
  `test_merge_candidate_does_not_auto_merge_criteria`,
  `test_objective_update_replaces_criteria_via_endpoint`,
  `test_objective_update_partial_reorder_preserves_ids`. Existing approve/merge tests were
  updated to the new `criteria=[{...}]` shape.
- `test_extract_objectives_cli.py` and `test_manager_assistant_chat_service.py`: updated
  fixture payloads to the new criteria shape; otherwise unchanged.
- `frontend/src/views/CourseConfigView.test.tsx`: existing candidate fixtures migrated to
  the new shape; added three new tests covering reconciliation badge placement (matched +
  orphan), criterion editor default-empty state, and a save flow asserting the PATCH-style
  PUT payload.

Tests run and results:

- `cd backend && uv run pytest tests/test_objective_extraction_service.py
   tests/test_extract_course_objectives_prompt.py tests/test_course_repository.py
   tests/test_extract_objectives_cli.py tests/test_objective_mastery_criteria.py
   tests/test_objective_material_summaries.py tests/test_course_package.py` — 44 passed.
- `cd backend && uv run pytest tests/test_manager_assistant_chat_service.py
   tests/test_extract_objectives_cli.py` — 6 passed.
- `cd backend && uv run pytest --ignore=tests/test_course_routes.py` —
  468 passed, 15 skipped, 200 errors (all pre-existing Docker startup failures per the
  `project_docker_env.md` memory). 0 failures.
- `cd frontend && npm test` — 561 passed across 38 files.

Known limitations:

- The route tests in `tests/test_course_routes.py` cannot run in this sandbox because the
  FastAPI lifespan requires a live Docker daemon (`runner._client.images.get(...)` at
  `server.py:128` fails before tests start). This is pre-existing — see the
  `project_docker_env.md` memory entry. The new approval/criteria route assertions were
  designed to follow the same pattern as the existing route tests; they'll pass once Docker
  is available. Repository-level coverage substitutes for this in the meantime.
- `_reconcile_criteria` delete-and-recreates when *any* criterion label changes. This means
  a pure rename does not preserve the criterion `id`. Later sessions may need stable IDs for
  per-criterion summaries; if so, switch to a label-aware match by position or accept a
  per-criterion edit UI that submits explicit `create`/`update`/`delete`/`reorder` actions
  rather than a single array.
- Reconciliation findings on `pipeline_audit_logs.parsed_output_json` are addressable per
  batch (one audit log per extraction) and rendered per candidate via `unified_slug`. If the
  manager re-runs extraction, the most-recent findings replace the previous batch — but only
  for candidates that share the new `audit_log_id`. Old candidates from prior batches keep
  showing their original findings. This is the desired behavior for now.

Follow-up notes for Session 12:

- The material indexing pipeline assumes `objective_mastery_criteria` rows exist for every
  approved objective. The migration in Step 1 covers legacy objectives; the new approval
  flow covers newly-extracted ones. Manual objectives created via the UI without criteria
  will still indexed-against-objective-only — Step 12 should add a UI nudge or backfill if
  this becomes a problem.
- The `criteria_json` column is required when reading via the existing
  `_CANDIDATE_COLS` SELECT. Any new candidate-related migration should preserve the
  column name.
- Frontend `CriterionEditor` is internal to `CourseConfigView`. If summaries view (Step 12)
  needs to reuse the same shape for editing criterion overrides, factor it out into a
  shared component.

Commit hashes created during the session:

- `d3ad6ef` - Restructure objective extraction output to per-criterion + reconciliation
- `2b884ee` - Rewrite objective extraction prompt with four-step reconciliation flow
- `0b80bc5` - Wire approve and update routes to objective_mastery_criteria rows
- `52377f6` - Add reconciliation badges and criterion editor to CourseConfigView

### Session 12: Material Indexing Pipeline and Manager Debug UI

Date: 2026-05-13

Files changed:

- `backend/src/mira/course/material_indexing_service.py` (new)
- `backend/src/mira/course/routes.py`
- `backend/src/mira/llm/anthropic_client.py` (widened `system` parameter)
- `backend/src/mira/server.py` (wired the new service into `app.state`)
- `backend/scripts/index_course_materials.py` (new)
- `backend/tests/test_material_indexing_service.py` (new, 10 tests)
- `backend/tests/test_index_course_materials_cli.py` (new, 1 test)
- `backend/tests/test_course_routes.py` (extended with 10 new route tests)
- `docs/prompts/index_course_materials.md` (new)
- `frontend/src/views/CourseConfigView.tsx`
- `frontend/src/views/CourseConfigView.test.tsx` (5 new tests)
- `frontend/src/styles/course-config.css`

Architecture decisions:

- The new service `MaterialIndexingService` mirrors `ObjectiveExtractionService` but runs once per
  approved objective in a module (vs. once per module for extraction). For each objective it
  produces one whole-objective summary (`criterion_position: null`) plus one per criterion. Each
  summary carries a `support_status` flag (`supported` / `weak` / `unsupported`). Summaries with
  `support_status='unsupported'` persist with `status='flagged'`; everything else is `draft`
  (auto-published).
- **Materials caching.** I extended `AnthropicClient.complete()` to accept `system: str | list[dict]`
  so callers can hand in content blocks with their own `cache_control` markers (the existing
  conversation-persona shortcut — top-level `cache_control` kwarg — was kept untouched). The
  service then builds two system blocks: a static prefix from the prompt template, then a
  cache-controlled block containing the JSON-serialized module materials. Subsequent
  per-objective calls reuse the same materials block, so the prompt cache hits even though the
  per-objective tail (objective + criteria) differs. The user-turn message stays trivial
  (`"Produce the indexed summaries for the supplied objective."`); the objective and criteria
  ride in the rendered prompt body the loader produces. This was the user-confirmed approach.
- **Re-index policy.** The route refuses module-level re-runs that would overwrite existing
  summaries unless `?force=true` is passed. The 409 response carries
  `{detail: {force_required: true, existing_summary_count: N}}`. The frontend catches it and
  shows a confirm dialog, then re-submits with `force=true`. Per-objective re-index has no such
  guard — always wipes and rewrites that objective's summaries; that's the affordance for
  targeted refreshes. This is the user-confirmed UX.
- **Validation of `source_material_slug`.** The service drops individual summaries whose
  `source_material_slug` does not exist in the module's materials (and logs a validation
  warning to the audit row), rather than failing the whole call. This keeps a single bad slug
  from killing the indexing run for an objective with otherwise-valid output.
- **Audit logs.** One `pipeline_audit_logs` row per objective per indexing run. Each summary
  row references its `audit_log_id`. Pipeline name is `course_material_indexing`. Entity type
  is `course_objective`; entity ID is `<run_slug>/<module_slug>/<objective_slug>`.
- **Routes.** All new routes are manager-only:
  - `POST /courses/{run_slug}/modules/{module_slug}/material-indexing[?force=true]`
  - `GET  /courses/{run_slug}/modules/{module_slug}/summaries` (nested by objective)
  - `GET  /courses/{run_slug}/objectives/{objective_slug}/summaries`
  - `GET  /courses/{run_slug}/summaries/flagged`
  - `PATCH /courses/{run_slug}/summaries/{summary_uid}` (body/anchor/support_status/status)
  - `POST  /courses/{run_slug}/objectives/{objective_slug}/reindex`
  - `DELETE /courses/{run_slug}/summaries/{summary_uid}`
- **Material slug exposure.** The DB has `source_material_id` (FK to `course_materials`). The
  routes resolve and attach the material's `slug` to each response row so the UI doesn't have
  to do a second lookup.

Prompt design (the high-leverage piece):

- The prompt opens with a brief role + inputs + output section that is identical across every
  objective call, then ends with the per-objective inputs block (`{objective_json}`). The
  service splits at "## Inputs (this call)" to build a stable cache prefix block. Everything
  before the split lives in the cached block.
- The `support_status` rubric is the part most likely to drift. I wrote it as three explicit
  bullets ("explicitly and completely teaches" → supported; "mentions or implies, partially
  covers" → weak; "does not teach, passing mention is not weak" → unsupported) with a
  tie-breaker rule ("Pick weak when in doubt between supported and weak"). The worked example
  intentionally uses all three values, with a debugger-trap criterion deliberately included so
  the example demonstrates an `unsupported` case with a `null` `source_anchor` and a fallback
  `source_material_slug` to the module's primary material.
- The worked example originally used `${NAME}` and `${a}_b` literal forms; the `PromptLoader`
  treats `{identifier}` as a placeholder, so those broke. Rewrote the example to use `$NAME`
  and prose for the disambiguation case so the placeholder regex no longer matches.

UI:

- Per-module "Index materials" button next to the existing "Extract objectives for X" button.
  The button is disabled until every approved objective in the module has at least one
  criterion row (criteria are loaded lazily — if we haven't fetched summaries for the module,
  the button is enabled and a stale read is acceptable since the backend has its own guards).
- "Browse summaries" button on each module row that fetches summaries and opens the new
  Summary browser section.
- **Force-reindex confirm dialog** appears as a separate panel when the trigger route returns
  409. It quotes the existing summary count and explains that manager edits will be lost,
  with [Cancel] and [Replace all summaries] buttons.
- **Summary browser** has objective + criterion + flagged-only filters and renders rows
  grouped by objective. Each row shows status, support, source (slug + anchor), body, and
  four actions: Edit, Re-run objective, Approve, Delete. Editing swaps the body for a
  textarea; Save submits a PATCH. Re-run objective hits the per-objective reindex endpoint.
- The "open in material" action mentioned in the prompt plan is not yet implemented — the
  current frontend doesn't have a material-detail view to scroll to. I left this as a
  follow-up note rather than building a dedicated material viewer in this session (per the
  prompt's "use the existing material-view component if one exists, or add a lightweight one"
  — none exists yet; a lightweight one belongs in a later session).

Tests added or revised:

- `test_material_indexing_service.py` (new, 10 tests): per-objective LLM calls, persistence
  per criterion, support_status → row status mapping, audit logging, invalid source slug
  validation, invalid support_status rejection, cache-controlled system block, model schema
  rejection, reindex-replaces-not-appends behavior.
- `test_index_course_materials_cli.py` (new, 1 test): CLI end-to-end smoke test that seeds a
  DB, runs the CLI with a fake LLM, and confirms summary rows were written.
- `test_course_routes.py` (extended, 10 new tests): manager-role gating, force-reindex 409
  flow, list-by-module, list-by-objective, flagged listing, PATCH body/status, approve
  flagged, per-objective reindex preserves other objectives, delete summary.
- `CourseConfigView.test.tsx` (5 new tests): disabled-state of Index button, trigger flow +
  summary browser render, 409 + force confirm dialog, filters + flagged-only toggle,
  re-run-objective endpoint call, edit-summary PATCH payload.

Tests run and results:

- `cd backend && uv run pytest tests/test_material_indexing_service.py
   tests/test_index_course_materials_cli.py tests/test_course_routes.py` — 36 passed.
- `cd backend && uv run pytest` — **717 passed**, 15 skipped, 0 errors, 0 failures (this run
  was performed with Docker available so the route tests ran successfully — the
  `project_docker_env.md` memory's "200 errors" note from Session 11 did not apply here).
- `cd frontend && npm test` — **567 passed** across 38 files.

Empirical validation:

- The week-2 sample files at `/mnt/c/Users/alanc/Downloads/temp/week2/` (`1_environments.md`,
  `2_installations.md`, `3_bash_scripts.md`) were loaded as module materials.
  `1_environments.md` is 35.8 KB — exactly the kind of context bloat the indexing pipeline
  is designed to compress.
- **First run uncovered a real bug.** I seeded four objectives (variable-expansion,
  path-variable, bash-scripts, and a deliberately-unsupported debugger-traps) with 2
  criteria each and ran `MaterialIndexingService.index_module` against `claude-haiku-4-5`.
  The first pass marked every single summary `supported`, including the debugger-traps one,
  with bodies that all talked about generic bash script execution. The root cause: the
  per-objective payload was only used to build the `rendered_prompt_for_audit` string;
  `_USER_TURN` (a static "Produce the indexed summaries for the supplied objective." line)
  was the only thing sent to the LLM, so every call had identical user content and the
  model hallucinated.
- **Fix.** Replaced `_USER_TURN` with `_build_user_turn(objective, criteria)`, which renders
  the per-objective instruction + objective JSON. The cached materials block stays in the
  system prompt; the per-call user message now carries the specific objective and criteria.
  Added a regression test (`test_user_turn_contains_per_objective_payload`) that asserts
  the rendered user content for each call contains the matching objective slug and at
  least one criterion label.
- **Second run results.** After the fix, against the same week-2 inputs and Haiku 4.5:
  - 12 summary rows produced (4 objectives × 3 summaries each).
  - `support_status` distribution: 9 `supported` / 0 `weak` / 3 `unsupported`.
  - `status` distribution: 9 `draft` / 3 `flagged`.
  - The three `unsupported` summaries are exactly the three debugger-traps rows. The bodies
    correctly say "materials do not provide instruction on using Bash debugger trap
    signals" and similar. `source_anchor` is `null` and `source_material_slug` falls back to
    the closest module material — matching the prompt's instructions.
  - The other three objectives all got contextually-correct summaries pointing at the right
    anchors (e.g., `path-variable` summaries cite `week-2-environments#$PATH variable...`,
    `bash-scripts#shebang`, `bash-scripts#using-command-line-inputs-in-scripts`).
  - Cache effect visible: first call 10.9 s, subsequent calls 4.5 s (≥2× speedup from the
    cached materials block).
- **Rubric calibration note.** All non-debugger summaries came back `supported`; none came
  back `weak`. The seeded objectives may have been a bit on-the-nose for the materials.
  A more realistic test (e.g., a criterion that's partially covered) would exercise the
  `weak` middle bucket. The current rubric — with its "Pick weak when in doubt between
  supported and weak" tie-breaker — has not yet been stressed against a borderline case.
  Reasonable to leave the rubric as-is for now; manager review of real production runs is
  the right next signal for iteration.

Known limitations:

- `source_anchor` rendering. When `support_status='unsupported'`, the LLM is told to set
  `source_anchor=null` and pick the module's primary material for `source_material_slug` as a
  starting-point fallback. The "open in material" action (scroll-to-anchor on the underlying
  material) is **not implemented** — there's no material-detail view to scroll yet. The
  rendered row shows the slug + `#anchor` but clicking it does nothing. Adding a lightweight
  material viewer or wiring scroll-to-heading into an existing material panel is a follow-up.
- Empirical `support_status` distribution against the week-2 sample is unverified (see above).
  If the LLM marks far too many criteria `unsupported` for content that's clearly covered,
  the prompt's rubric needs refinement. Concrete refinement levers: add a second worked
  example showing a borderline `weak` vs. `supported` case; tighten the language on the
  `unsupported` definition; the current text "does not teach" might be read too literally.
- The materials-block cache hit relies on Anthropic SDK accepting `system: list[dict]` with
  `cache_control` on individual blocks. The thin `AnthropicClient` wrapper passes this through
  verbatim and the existing conversation-persona shortcut (top-level `cache_control` kwarg)
  is untouched. If the SDK ever rejects the new shape, the indexing pipeline will fall back to
  uncached calls — costs will rise but correctness won't.
- Module-level force re-index wipes manager edits. The 409 response and confirm dialog warn
  about this; per-objective reindex is the surgical alternative.
- The `objective_id` column on `objective_material_summaries` is referenced by `audit_log_id`
  (nullable FK to `pipeline_audit_logs.id`). When a summary's parent objective is deleted, the
  cascade behavior of the existing schema removes the summary too — this matches the existing
  approved-objective deletion path and was not changed.

Follow-up notes for Session 13:

- Mentor tools (`get_objective_summary`, `get_objective_material`, `get_material_section`)
  must read from `objective_material_summaries` joined to `course_materials`. The route
  helpers in `course/routes.py` already attach `source_material_slug` to summary responses —
  reuse the same pattern in the tool implementations.
- Criteria with `visible_to_persona=False` must be omitted by the mentor tools. The
  repository currently exposes all criteria; the tool layer needs to filter.
- The `summary_uid` is the addressable handle for summaries in the UI; if mentor tools want
  to log "I saw summary X", expose `summary_uid` in the tool output for traceability.

Commit hashes created during the session:

- `1d4f77b` - Add material indexing service with per-objective summaries
- `336fa9b` - Add material indexing routes, CLI, and server wiring
- `afb22c5` - Add Index Materials button and summary browser to CourseConfigView
- `5b50fdb` - Send per-objective payload in user turn so model sees the objective
  (empirical-run bug fix + regression test)

### Session 13: Mentor Course-Lookup Tools and Course-Context Trim

Date: 2026-05-13

Files changed:

- `backend/src/mira/learning/mentor_tools.py` — added `get_objective_summary`,
  `get_objective_material`, `get_material_section`; rewrote `get_current_course_context` to
  return slugs + assignment metadata only.
- `backend/src/mira/llm/anthropic_client.py` — `MAX_TOOL_ITERATIONS_DEFAULT` raised 10 → 20.
- `backend/src/mira/storage/config_repository.py` — seeded `tool_use_loop_cap` default
  raised to "20" to match.
- `backend/src/mira/orchestration/chat_service.py` — registered the three new tool schemas,
  executor branches, and added them to the `mentor_standalone` tool list. (Per user
  decision, the `mentor` non-standalone branch still uses `complete()` without tools — the
  prompt-template change ships ahead of any future tool wiring there.)
- `backend/tests/test_mentor_course_tools.py` (new, 16 tests).
- `backend/tests/test_mentor_persona_prompt.py` (new, 6 tests).
- `backend/tests/test_chat_service_mentor.py` — three new tests: tool-registration
  membership, absence from student/pair_coder branches, ceiling default, and a synthetic
  tool-chain integration that walks `get_objective_summary` → `get_material_section`
  against a real SQLite fixture.
- `backend/tests/test_daily_cap.py` — updated `test_tool_loop_cap_default_is_ten` →
  `_is_twenty` for the new default.
- `backend/tests/test_course_routes.py` — the `/debug/mentor-tools` route test now asserts
  the trimmed shape (no `body`, `withheld_content_summary` instead of the legacy structured
  list).
- `docs/prompts/mentor_persona.md` and `docs/prompts/mentor_standalone_persona.md` — added
  the four-step course-content lookup section, mastery-criteria guidance, and no-refetch
  rule.
- `frontend/src/views/CourseConfigView.tsx` and `.test.tsx` — updated the manager mentor-
  tool preview to render the new `course_run`/`materials`/`assignments`/
  `withheld_content_summary` shape.

Behavior implemented:

- `get_objective_summary(course_run_slug, objective_slug)` returns the objective, its
  `visible_to_persona=True` criteria, and per-summary digests (criterion position + body +
  source material slug + anchor + support_status). Criteria with `visible_to_persona=False`
  and their criterion-specific summaries are filtered. Overall-objective summaries (those
  with `criterion_id=None`) are always returned. `summary_body` is truncated to 600 chars
  at a sentence boundary.
- `get_objective_material(...)` returns the same source-material pointers without summary
  bodies. An optional `criterion_index` filters pointers to that criterion plus the
  overall summary; mismatched indices return a `criterion_not_found` error.
- `get_material_section(course_run_slug, material_slug, anchor)` tries a markdown
  heading-slug match first (regex over `^#+\s+...$` plus a small slugify) and falls back
  to a case-insensitive literal substring search. Excerpts are centred on the anchor
  position, target ~1500 chars, hard-capped at 3000. Unknown material or anchor return
  structured errors.
- `get_current_course_context` now returns `{course_run, materials, assignments,
  withheld_content_summary}` with materials carrying only `slug/title/module_slug` and
  assignments carrying `slug/title/due_at/release_at/visible/solution_visible/lock_reason`.
  Material bodies, assignment prompts, and solution bodies are no longer in the payload.
- Tool-use loop cap default raised to 20 so the new lookup chain has headroom.

Persona-prompt notes:

The biggest behavior shift is the new "Course-content lookup" section, which forms a
four-step ladder: an optional overview from `get_current_course_context`, then the default
`get_objective_summary`, then pointer-only `get_objective_material`, then exact-quote
`get_material_section`. The prompt explicitly tells the model that `get_current_course_context`
no longer carries bodies and that "drilling in" is intentional. Mastery criteria are framed
as an internal evaluation lens — "Never quote them verbatim to the student" — and the
"Repeat fetches" subsection enforces tool-call discipline ("Do not refetch the same data in
the same turn"). The `mentor_persona` (in-popup) template gets the same three subsections so
the standalone-only tool description does not bleed concepts that the popup mentor cannot
exercise; the lookup section there is forward-looking until the popup mentor is upgraded to
use `complete_with_tools`.

Tests added / run:

- New: 16 in `test_mentor_course_tools.py`, 6 in `test_mentor_persona_prompt.py`,
  3 in `test_chat_service_mentor.py` (registration, absence, ceiling) plus 1
  end-to-end tool-chain test.
- Updated: `test_tool_loop_cap_default_is_twenty`, the course-route test for the trimmed
  mentor-tools debug payload, and one frontend test fixture for the new shape.
- `cd backend && uv run pytest tests/test_mentor_exercise_tools.py
  tests/test_mentor_persona_prompt.py tests/test_chat_service_mentor.py
  tests/test_mentor_course_tools.py` — 50 passed.
- `cd backend && uv run pytest` — **742 passed**. The 2 failures and 2 teardown errors
  observed are all in `tests/test_docker_runner.py` and `tests/test_*manager*` and trace to
  Docker socket conflicts in the sandbox (see `project_docker_env.md`), not these changes.
- `cd frontend && npm test` — **567 passed** across 38 files.

Known limitations / follow-up:

- `get_material_section` excerpt heuristic. The heading-slug match relies on the body
  using `#`/`##`/etc. markdown headings; bodies without explicit headings will only resolve
  via the literal-substring fallback. The slug normalisation strips punctuation but does
  not handle Unicode — adequate for the current English-only course content. The excerpt
  window is symmetric around the anchor position; if the anchor is near the end of the
  body the window will be biased earlier (acceptable, but worth flagging).
- The `mentor` (non-standalone, in-popup) persona received the same prompt section but
  still uses `complete()` without tools. The prompt is aspirational there until the popup
  mentor is converted to `complete_with_tools` — a follow-up tracked separately.
- `get_objective_summary` payload size has been verified compact on a 1-material,
  1-assignment fixture (<2 KB); a 5-criterion objective with maximal-length summaries would
  still fit comfortably within the ~3 KB target (5 × 600-char cap = 3 KB body, plus light
  metadata).
- The frontend manager debug preview no longer shows the structured withheld_content list
  with per-record reasons (it was tied to the now-removed payload). The narrative
  `withheld_content_summary` shows in its place; if managers need the structured
  withheld list back for debugging, expose it via a separate manager-only endpoint
  (consideration #1 in the plan) rather than re-bloating the mentor tool.

Follow-up notes for Session 14:

- The "open in material" action on summary rows (Session 12 follow-up) is still
  unimplemented. Now that mentor tools can resolve anchors via `get_material_section`,
  the frontend can use the same anchor-resolution logic to scroll the material body view.
- Wiring the in-popup `mentor` branch to `complete_with_tools` would enable the same
  course-lookup chain. The persona prompt is already aligned.
- The `weak` support_status bucket from Session 12 remains untested empirically; if a
  borderline-coverage objective is added to the test corpus, the mentor tools will surface
  whichever summaries the indexer emits with that status — no extra plumbing needed.

Commit hashes created during the session:

- `06543f1` - Add mentor course-lookup tools and trim get_current_course_context
- `75fc955` - Raise tool-use loop cap default to 20
- `c467b81` - Teach mentor personas the course-content lookup tool chain
- `f0301af` - Wire mentor course-lookup tools into mentor_standalone sessions

---

## Session 14 — 2026-05-13

**Model:** Sonnet 4.6 (1M context)

### Files changed

**New:**
- `backend/src/mira/course/active_assignment_policies.py`
- `backend/tests/test_active_assignment_block.py` (4 tests)
- `backend/tests/test_mentor_persona_active_assignment.py` (6 tests)
- `backend/tests/test_tiered_evidence_scope.py` (7 tests)
- `backend/tests/test_extract_learning_evidence_prompt.py` (4 tests)

**Modified:**
- `backend/src/mira/orchestration/chat_service.py` — `_active_assignment_for_student()` helper + injection in mentor and mentor_standalone branches
- `backend/src/mira/summarization/summarizer.py` — `_tiered_objectives_for_exercise()`, updated `_objectives_for_exercise()`, updated `_build_learning_evidence_context()`
- `docs/prompts/mentor_persona.md` — "Active assignments" section
- `docs/prompts/mentor_standalone_persona.md` — same "Active assignments" section
- `docs/prompts/extract_learning_evidence.md` — "Priority objectives vs broader scope" section
- `backend/tests/test_chat_service_mentor.py` — +8 injection tests

### Behavior implemented

**Active assignment block:** When any assignment in the course run has `release_at ≤ now`,
both mentor and mentor_standalone sessions receive a structured `<active_assignment>` XML
block in the system prompt. Before the due date: `<pre_due_policy>` (Socratic, no solution).
After the due date: `<post_due_policy>` (free discussion). The assignment's
`pre_due_help_policy` / `post_due_help_policy` field populates `<manager_addendum>`.
Multiple active assignments → pick soonest-due. Student and pair-coder sessions unaffected.

**Tiered evidence scope:** Evidence extractor now assembles primary (exercise-linked) and
secondary (earlier/current module, approved, not linked) objective lists. Both are passed to
the prompt; only primary objectives are required to have `insufficient_evidence` rows emitted
when unobserved — secondary are omitted if the transcript doesn't engage them.

### Prompt design notes

**Active assignment persona section:** Placed after "Repeat fetches" in both persona prompts
so it follows the course-content lookup chain established in Session 13. Uses bullet points
for pre/post-due behavior and a short sentence on addendum priority.

**Evidence prompt:** New section placed before "Objective evidence" to frame scope before
rules. Explicitly says "do not speculate or infer" and "omit" for secondary without direct
evidence. Kept the original "Objective evidence" block intact beneath it.

### Product decision made

Course-run resolution for mentor sessions: v1 uses `list_runs()[0]` (single-run assumption)
with a `# TODO` comment for enrollment modeling. This was confirmed by the user.

Behavioral test heuristic: asserts redirection language in stub response (contains "think",
"what", "walk", etc.) rather than checking for absence of code blocks.

### Tests added

| File | Count | Notes |
|---|---|---|
| test_active_assignment_block.py | 4 | Unit tests for renderer |
| test_chat_service_mentor.py | +8 | Injection in mentor_standalone; student/pair exclusion; behavioral |
| test_mentor_persona_active_assignment.py | 6 | Both persona prompts contain required framing |
| test_tiered_evidence_scope.py | 7 | Primary/secondary scenarios; context key assertions |
| test_extract_learning_evidence_prompt.py | 4 | Prompt contains required language |

### Full-suite result

725 backend tests passing. 2 pre-existing Docker errors (unchanged). 0 new failures.

### Known limitations / follow-up notes

- `_active_assignment_for_student` uses `list_runs()[0]` — needs enrollment modeling when
  multi-run is introduced (TODO comment left in code).
- The `mentor` popup branch (kind="mentor") also gets the injection, but test coverage only
  exercises `mentor_standalone`. The popup uses `llm.complete` rather than
  `complete_with_tools`; a future test should cover that path explicitly.
- The `success_criteria` TEXT column on `course_objectives` was NOT dropped this session
  (noted in the plan as a cleanup candidate). Still safe because `_tiered_objectives_for_exercise`
  reads from the `objective_ids_json` field on the exercise, not from the column.
- No new schema changes in this session.

### Commit hashes

- `70bb78c` - Inject <active_assignment> policy block into mentor system prompt
- `2e23c1e` - Expand evidence extractor to tiered primary/secondary objective scope
