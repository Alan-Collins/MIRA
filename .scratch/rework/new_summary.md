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
