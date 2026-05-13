# Rework Implementation Summary

This file is a running implementation log for the course timeline, evidence records, and
debuggable pipeline rework.

Each implementation session must append a new section with:

- Session number and title
- Date
- Files changed
- Behavior implemented
- Tests added or revised
- Tests run and results
- Known limitations
- Follow-up notes for the next session
- Commit hashes created during the session

## Session Log

### Session 1: Course Timeline Schema And Repositories

Date: 2026-05-10

Files changed:

- `backend/src/mira/course/__init__.py`
- `backend/src/mira/course/visibility.py`
- `backend/src/mira/execution/docker_runner.py`
- `backend/src/mira/storage/course_repository.py`
- `backend/src/mira/storage/evidence_repository.py`
- `backend/src/mira/storage/exercise_repository.py`
- `backend/src/mira/storage/pipeline_audit_repository.py`
- `backend/src/mira/storage/schema.sql`
- `backend/src/mira/storage/sqlite.py`
- `backend/tests/test_config_repository.py`
- `backend/tests/test_course_repository.py`
- `backend/tests/test_course_visibility.py`
- `backend/tests/test_evidence_repository.py`
- `backend/tests/test_exercise_repository.py`
- `backend/tests/test_pipeline_audit_repository.py`

Schema/repository decisions made:

- Added stable logical IDs/slugs for course templates, runs, modules, materials, assignments,
  objectives, audit logs, evidence events, and hidden test runs. SQLite row IDs remain internal
  primary keys.
- Added scheduled exercise fields directly to `exercises` to preserve existing exercise behavior
  while layering status/date/archive gates on top.
- Stored exercise objective references and success criteria as JSON text fields for this session;
  this keeps import/export-friendly logical IDs available without introducing a join table before
  route/UI behavior exists.
- Added `course_materials.status`/`archived_at` and `course_assignments.status`/`archived_at` so
  the centralized visibility helper can produce consistent debug reasons for course records.
- Made `student_objective_states` key by `(user_id, course_run_id, objective_id)` so derived state
  is semester/run-specific.
- Kept evidence events append-only at the repository API level.

Behavior implemented:

- Course template, run, module, material, assignment, and objective repository creation/list/get
  and targeted update helpers.
- Repository-level course visibility preview for materials and assignments, including hidden
  reasons.
- Centralized date-gating helpers with injectable `now`.
- Assignment solution gating that strips locked solution content for student-facing reads.
- Pipeline audit log persistence for rendered prompt, inputs, output config, raw/parsed output,
  validation errors, screener result, status, and duration.
- Evidence event append/list, student objective state upsert/read, and hidden test run persistence.
- Exercise scheduled fields and visibility preview with debug reasons.

Tests added or revised:

- Added `backend/tests/test_course_repository.py`.
- Added `backend/tests/test_course_visibility.py`.
- Added `backend/tests/test_pipeline_audit_repository.py`.
- Added `backend/tests/test_evidence_repository.py`.
- Extended `backend/tests/test_exercise_repository.py` for scheduled fields and visibility preview.
- Updated `backend/tests/test_config_repository.py` to assert the `CONFIG_DEFAULTS` source of truth
  instead of a stale literal.

Tests run and results:

- `uv run pytest tests/test_course_visibility.py tests/test_course_repository.py tests/test_pipeline_audit_repository.py tests/test_evidence_repository.py` - 16 passed.
- `uv run pytest tests/test_exercise_repository.py` - 41 passed.
- `uv run pytest tests/test_config_repository.py::test_get_returns_seeded_value tests/test_docker_runner.py::test_docker_runner_memory_limit` - 2 passed.
- `uv run pytest` - 611 passed, 1 warning.

Regressions fixed:

- Tightened Docker runner memory isolation by setting `memswap_limit` to match `mem_limit`, making
  the existing memory-limit regression test deterministic in this environment.
- Corrected the config repository seeded-value test to track `CONFIG_DEFAULTS["max_tokens"]`.

Known limitations:

- No import/export, backend routes, manager UI, objective extraction worker, or debug CLI was
  implemented in this session.
- Course repository methods are intentionally scoped to the data-layer operations needed by the
  first session; richer filtering and manager route authorization are deferred.

Follow-up notes for session 2:

- Wire the new repositories into backend routes and manager-only dependencies.
- Expose visibility preview endpoints that return both visible records and hidden reasons.
- Ensure student/mentor-facing assignment reads use `get_assignment_for_student` or equivalent
  solution-gated access.

Commit hashes created during the session:

- `645adc1` - Add course timeline storage foundation

### Session 2: Manager Course/Module UI And Material Input

Date: 2026-05-10

Files changed:

- `backend/src/mira/course/routes.py`
- `backend/src/mira/server.py`
- `backend/src/mira/storage/course_repository.py`
- `backend/tests/test_course_routes.py`
- `frontend/src/App.tsx`
- `frontend/src/lib/navigate.ts`
- `frontend/src/styles/course-config.css`
- `frontend/src/styles/index.css`
- `frontend/src/views/CourseConfigView.tsx`
- `frontend/src/views/CourseConfigView.test.tsx`
- `frontend/src/views/ManagerHomeView.tsx`

Behavior implemented:

- Wired `CourseRepository` into FastAPI app state and mounted manager course routers.
- Added manager-only course template endpoints for create/list/get/update.
- Added manager-only course run endpoints for create/list/get/update and a full detail payload
  containing modules, materials, assignments, and approved objectives.
- Added manager-only module create/list/get/update routes.
- Added manager-only material create/list/get/update/delete routes.
- Added manager-only assignment create/list/get/update/delete routes.
- Added manager-only approved objective create/list/get/update/delete routes.
- Added manager-only course visibility preview endpoint that returns visible/hidden materials and
  assignments, hidden reasons, solution lock state, and locked solution content for debugging.
- Added a student/mentor-facing assignment context endpoint that withholds assignment solution
  content before `solution_visible_from` and reports the lock reason without exposing the solution.
- Built a compact manager `CourseConfigView` linked from `ManagerHomeView`, with course run
  selection/creation, module creation, Markdown/text material paste and simple file upload,
  assignment dates/help policies/solution body input, manual objective create/edit, clear IDs/slugs,
  and an embedded visibility debug panel.

Tests added or revised:

- Added `backend/tests/test_course_routes.py` for manager authorization, CRUD route behavior,
  material body preservation, assignment policy/date preservation, visibility hidden reasons,
  locked-solution debug visibility, and student-safe solution withholding.
- Added `frontend/src/views/CourseConfigView.test.tsx` for rendering, course/module creation,
  material/assignment/objective submissions, objective editing, file upload, and debug hidden
  reason display.
- Updated manager home routing tests indirectly by adding the course configuration route/card.

Tests run and results:

- `uv run pytest tests/test_course_routes.py` - 4 passed.
- `uv run pytest tests/test_course_routes.py tests/test_course_repository.py` - 9 passed.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- CourseConfigView.test.tsx` - 6 passed.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- CourseConfigView.test.tsx ManagerHomeView.test.tsx` - 10 passed.
- `uv run pytest` - 615 passed, 1 existing warning in `test_pipeline_trigger.py`.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` - 543 passed. Existing jsdom
  warnings from Settings export navigation and CodeMirror measurement still appear but do not fail.

Known limitations:

- LLM objective extraction, import/export, PDF/PowerPoint/image/OCR/ZIP handling, and debug CLI
  tooling remain intentionally unimplemented.
- The course UI is operational CRUD/debug tooling and does not yet include richer filtering,
  bulk actions, or template-to-run cloning.

Follow-up notes for session 3:

- Route later mentor/student context assembly through the new student-safe assignment context or
  repository gate so locked solutions are never sent to normal persona prompts.
- Reuse the visibility preview contract for any broader course timeline/debug surfaces.
- Consider template/run cloning only when the import/export/template workflow is scheduled.

Commit hashes created during the session:

- `59b16ad` - Add manager course configuration

### Session 3: LLM Objective Extraction Workflow

Date: 2026-05-10

Files changed:

- `backend/scripts/extract_objectives.py`
- `backend/src/mira/course/objective_extraction_service.py`
- `backend/src/mira/course/routes.py`
- `backend/src/mira/server.py`
- `backend/src/mira/storage/course_repository.py`
- `backend/src/mira/storage/schema.sql`
- `backend/src/mira/storage/sqlite.py`
- `backend/tests/test_course_routes.py`
- `backend/tests/test_extract_objectives_cli.py`
- `backend/tests/test_objective_extraction_service.py`
- `docs/prompts/extract_course_objectives.md`
- `frontend/src/styles/course-config.css`
- `frontend/src/views/CourseConfigView.test.tsx`
- `frontend/src/views/CourseConfigView.tsx`

Behavior implemented:

- Added `extract_course_objectives` prompt guidance for internal curriculum analysis.
- Added `OBJECTIVE_EXTRACTION_OUTPUT_CONFIG` and a service that uses structured LLM output
  instead of Markdown parsing.
- Added full audit logging for objective extraction success, invalid output, and LLM exceptions,
  including rendered prompt, input JSON, output config, raw output, parsed output, validation
  error, model/label, status, duration, and timestamps.
- Extended objective candidates to preserve source material slug references and the audit log link.
- Added manager routes to trigger module extraction, list candidates, approve candidates, reject
  candidates, merge candidates into an existing approved objective, and inspect candidate audit
  debug details.
- Approval creates an approved course objective from the candidate; rejection does not create an
  objective; merge links the candidate to an existing approved objective without applying automatic
  content rewrite or deduplication policy.
- Wired `PipelineAuditRepository` and `ObjectiveExtractionService` into FastAPI app state.
- Added `backend/scripts/extract_objectives.py` CLI:
  `uv run python scripts/extract_objectives.py --course-run <run_slug> --module <module_slug>`.
- Extended the manager course UI so managers can run extraction from a module row, review candidate
  labels/rationales/source materials, approve/reject/merge candidates, and inspect audit/debug
  details from the candidate row.

Tests added or revised:

- Added `backend/tests/test_objective_extraction_service.py` for output-config pass-through,
  success audit logging, invalid-output audit logging, exception audit logging, and candidate
  persistence with source material slugs.
- Added `backend/tests/test_extract_objectives_cli.py` for CLI-triggered extraction through the
  shared service/repository path.
- Extended `backend/tests/test_course_routes.py` for trigger/list/debug candidate routes and
  approve/reject/merge behavior.
- Extended `frontend/src/views/CourseConfigView.test.tsx` for extraction trigger, candidate render,
  review controls, merge endpoint payload, and audit debug display.

Tests run and results:

- `uv run pytest tests/test_objective_extraction_service.py tests/test_extract_objectives_cli.py tests/test_course_routes.py::test_manager_can_trigger_and_review_objective_candidates tests/test_course_routes.py::test_manager_can_approve_reject_and_merge_objective_candidates` - 6 passed.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- CourseConfigView.test.tsx` - 8 passed.
- `uv run pytest tests/test_course_repository.py tests/test_pipeline_audit_repository.py tests/test_course_routes.py tests/test_objective_extraction_service.py tests/test_extract_objectives_cli.py` - 17 passed.
- `git diff --check` - passed.
- `uv run pytest` - 621 passed, 1 existing coroutine warning in `test_profile_repository.py`.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` - 545 passed. Existing jsdom
  Settings export navigation warnings and CodeMirror measurement warnings still appear but do not
  fail the suite.

Known limitations:

- Merge intentionally records the manager's chosen target objective but does not automatically
  combine text, success criteria, or source references; managers can use the existing objective edit
  route/UI for that policy-sensitive content change.
- Extraction currently uses module-linked course materials only; broader material selection,
  assignment-solution inclusion policy, bulk extraction, and richer candidate filtering remain
  future work.
- Candidate review controls are operational manager tooling and do not yet hide actions based on
  candidate status.

Follow-up notes for session 4:

- When evidence extraction starts, link evidence/debug views back through candidate audit records
  and approved objectives.
- Decide whether objective merge should gain an explicit manager-authored edit/merge form before
  any automatic content-combination behavior is introduced.
- Consider adding candidate filtering by status/module once real courses produce many candidates.

Commit hashes created during the session:

- `0fddd4d` - Add objective extraction workflow
- Summary entry committed separately after this implementation commit.

### Session 4: Exercise Redesign And Scheduling

Date: 2026-05-10

Files changed:

- `backend/src/mira/course/visibility.py`
- `backend/src/mira/exercise/routes.py`
- `backend/src/mira/orchestration/chat_service.py`
- `backend/src/mira/storage/exercise_repository.py`
- `backend/tests/test_exercise_routes.py`
- `backend/tests/test_mentor_exercise_tools.py`
- `docs/prompts/mentor_standalone_persona.md`
- `frontend/src/styles/exercise-config.css`
- `frontend/src/views/ExerciseConfigView.test.tsx`
- `frontend/src/views/ExerciseConfigView.tsx`
- `frontend/src/views/ExerciseListView.test.tsx`

Behavior implemented:

- Exposed scheduled exercise fields through manager exercise routes: `slug`, `course_run_id`,
  `module_id`, `status`, `available_from`, `available_until`, and `archived_at`.
- Added explicit `objective_references` route payloads backed by deterministic JSON storage:
  ordered objective slugs in `objective_ids_json` and per-objective success criteria in
  `objective_success_criteria_json`.
- Added explicit `completion_criteria`, `hidden_tests`, and `hidden_test_language` create/update
  fields; hidden tests are manager-visible but omitted from student-facing active-list responses.
- Made manager-created exercises default to `draft`; explicit `status: available` or activation
  publishes them through computed scheduled availability.
- Added scheduled availability filtering for student active lists, including draft/future/expired/
  archived hiding and an optional `at` debug query parameter.
- Added `GET /exercises/{exercise_id}/debug/availability?at=...` for manager inspection of
  visibility status, hidden reason, objective links, completion criteria, and hidden-test presence.
- Preserved archive-on-edit reset behavior for exercise updates.
- Updated the mentor `create_exercise` tool schema and executor to forward explicit objective,
  success, completion, and hidden-test fields when supplied.
- Added criteria blocks to exercise persona prompt assembly without exposing hidden tests.
- Updated mentor standalone prompt guidance so acceptance/completion criteria are not squeezed into
  `topics` or `manager_prompt`.
- Extended the manager exercise config UI with schedule/status controls, approved objective
  selection from course runs, per-objective success criteria editing, completion criteria, pair-
  coding hidden test fields, and an availability debug panel.
- Kept the student exercise list relying on backend-visible exercises and added a regression test
  that hidden tests are not rendered even if accidentally returned.

Tests added or revised:

- Extended `backend/tests/test_exercise_routes.py` for create/update route fields, scheduled
  active-list behavior, hidden-test privacy, and availability debug output.
- Extended `backend/tests/test_mentor_exercise_tools.py` for mentor tool forwarding of explicit
  criteria and hidden-test fields.
- Extended `frontend/src/views/ExerciseConfigView.test.tsx` for schedule/status controls,
  objective success criteria payloads, and pair-coding hidden-test saves.
- Extended `frontend/src/views/ExerciseListView.test.tsx` to assert hidden tests are not displayed.

Tests run and results:

- `uv run pytest tests/test_exercise_routes.py::test_create_exercise_accepts_schedule_objectives_and_private_hidden_tests tests/test_exercise_routes.py::test_active_list_uses_scheduled_availability_and_hides_private_fields tests/test_exercise_routes.py::test_debug_availability_returns_reason_and_private_summary` - 3 passed after implementation.
- `uv run pytest tests/test_mentor_exercise_tools.py::test_create_exercise_tool_forwards_explicit_criteria_fields` - 1 passed.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- ExerciseConfigView.test.tsx ExerciseListView.test.tsx` - 56 passed.
- `git diff --check` - passed.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` - 549 passed. Existing jsdom
  Settings export navigation warnings, PreferredNameForm act warnings, and CodeMirror measurement
  warnings still appear but do not fail the suite.
- `uv run pytest` - 625 passed, 1 existing coroutine warning in `test_pipeline_trigger.py`.

Known limitations:

- Hidden tests are persisted and private, but there is still no hidden-test execution runner; that
  remains session 5.
- Exercise objective references use approved objective slugs in JSON fields rather than a join
  table, matching the session 1 import/export-friendly decision.
- Student-facing session joins by explicit exercise ID still trust the selected exercise; the
  active-list visibility gate now prevents hidden exercises from normal selection.
- The manager availability debug UI is compact operational tooling; richer filtering and direct
  course-run/module drilldown can come later.

Follow-up notes for session 5:

- Implement hidden-test execution against the stored `hidden_tests`/`hidden_test_language` fields
  without exposing test bodies to students or persona prompts.
- Record hidden-test run artifacts in the existing hidden-test/pipeline audit storage so failures
  are inspectable.
- Consider tightening direct WebSocket exercise joins to reject currently unavailable exercise IDs
  once hidden-test execution and assignment gates share the same enforcement surface.

Commit hashes created during the session:

- `f4f62bd` - Add scheduled exercise criteria workflow
- Summary entry committed separately after this implementation commit.

### Session 5: Hidden Pair-Coding Test Tool

Date: 2026-05-11

Files changed:

- `backend/scripts/run_hidden_tests.py`
- `backend/src/mira/execution/hidden_tests.py`
- `backend/src/mira/llm/anthropic_client.py`
- `backend/src/mira/manager/analytics_routes.py`
- `backend/src/mira/manager/analytics_service.py`
- `backend/src/mira/orchestration/chat_service.py`
- `backend/src/mira/server.py`
- `backend/src/mira/storage/evidence_repository.py`
- `backend/src/mira/summarization/summarizer.py`
- `backend/tests/test_chat_service_pair.py`
- `backend/tests/test_evidence_repository.py`
- `backend/tests/test_manager_analytics_routes.py`
- `backend/tests/test_run_hidden_tests_cli.py`
- `docs/prompts/extract_manager_insights.md`
- `docs/prompts/pair_coder_driver_persona.md`
- `docs/prompts/pair_coder_nav_persona.md`
- `frontend/src/components/manager/EvidenceModal.tsx`
- `frontend/src/components/manager/EvidenceModal.test.tsx`

Behavior implemented:

- Added a private `run_hidden_tests` tool for pair-coder sessions when the active exercise has
  hidden tests and hidden-test persistence is available.
- Kept the hidden-test language model to the obvious v1 supported by the existing runner:
  Python and Bash only, with a simple combined script harness.
- Hidden tests run against the current saved conversation code snapshot, falling back to starter
  code only when no snapshot exists.
- Hidden-test results are returned only through the LLM tool-result path; they are not broadcast as
  `terminal_output` and are not appended as visible chat messages.
- Persisted every hidden-test run to `hidden_test_runs` with code snapshot, private test code,
  stdout, stderr, exit code, status, user, exercise, and timestamp.
- Added runner status classification for pass, fail, timeout, and runner-busy cases.
- Added `EvidenceRepository.list_hidden_test_runs` for later evidence extraction and debug access.
- Added hidden-test run context to manager analytics extraction prompts with explicit guidance that
  functional checks are not proof of conceptual mastery.
- Added manager-only hidden-test debug endpoint:
  `GET /manager/analytics/evidence/{conv_id}/hidden-test-runs`.
- Added a manager Evidence modal `Hidden Tests` tab for pair-coding evidence, showing exercise
  slug/title, code snapshot, hidden test code, stdout, stderr, exit code, status, and timestamp.
- Added CLI utility:
  `uv run python scripts/run_hidden_tests.py --conv-id <conv_id>`.
- Updated pair-coder prompt guidance so personas may use hidden-test results internally but must not
  disclose hidden test code, raw hidden output, or exact private assertions to students.

Tests added or revised:

- Extended `backend/tests/test_chat_service_pair.py` for hidden-tool availability only in
  pair-coder hidden-test sessions, absence from TA office hours/mentor popup/mentor standalone,
  current-code snapshot usage, private success/failure results, runner-busy handling, timeout
  handling, persistence, and no terminal/chat leakage.
- Extended `backend/tests/test_evidence_repository.py` for hidden-test run retrieval by
  conversation.
- Extended `backend/tests/test_manager_analytics_routes.py` for manager authorization and debug
  artifact payloads.
- Added `backend/tests/test_run_hidden_tests_cli.py` for CLI execution and persistence.
- Extended `frontend/src/components/manager/EvidenceModal.test.tsx` for the manager hidden-test
  debug tab.

Tests run and results:

- `uv run pytest tests/test_chat_service_pair.py::test_hidden_test_tool_available_for_pair_coder_with_hidden_tests tests/test_chat_service_pair.py::test_hidden_test_tool_not_available_without_hidden_tests tests/test_chat_service_pair.py::test_hidden_test_tool_runs_privately_and_persists_success tests/test_chat_service_pair.py::test_hidden_test_tool_runs_privately_and_persists_failure tests/test_chat_service_pair.py::test_hidden_test_tool_reports_runner_busy_privately tests/test_chat_service_pair.py::test_hidden_test_tool_reports_timeout_privately tests/test_evidence_repository.py::test_list_hidden_test_runs_for_conversation tests/test_manager_analytics_routes.py::test_hidden_test_runs_endpoint_returns_debug_artifacts` - 8 passed.
- `uv run pytest tests/test_chat_service_pair.py::test_hidden_test_tool_not_offered_to_ta_office_hours tests/test_chat_service_pair.py::test_hidden_test_tool_not_offered_to_mentor_popup tests/test_chat_service_pair.py::test_hidden_test_tool_not_offered_to_mentor_standalone` - 3 passed.
- `uv run pytest tests/test_chat_service_pair.py tests/test_anthropic_client.py tests/test_evidence_repository.py tests/test_manager_analytics_routes.py tests/test_manager_analytics_extraction.py tests/test_summarization.py` - 95 passed.
- `uv run pytest tests/test_run_hidden_tests_cli.py` - 1 passed.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- EvidenceModal.test.tsx` - 6 passed.
- `git diff --check` - passed.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` - 550 passed. Existing jsdom
  Settings export navigation warnings, PreferredNameForm act warnings, and CodeMirror measurement
  warnings still appear but do not fail the suite.
- `uv run pytest` - 639 passed, 1 existing coroutine warning in pipeline-related tests.

Known limitations:

- The hidden-test harness is intentionally the simple v1 combined-script model for Python/Bash.
  Import-oriented two-file semantics for `solution.py` were not added.
- Hidden-test results are available to manager debug surfaces and pipeline context, but hidden
  tests still should not be treated as proof of conceptual mastery without transcript evidence.
- Direct WebSocket joins to unavailable exercise IDs remain a broader gating follow-up from
  session 4.

Follow-up notes for session 6:

- Reuse `hidden_test_runs` as an auxiliary signal for evidence extraction while preserving the
  "functional check, not mastery proof" rule.
- Consider whether manager analytics should show hidden-test status summaries in higher-level
  reports after evidence records are introduced.
- If future course authors need `solution.py` import semantics, design that as an explicit runner
  interface extension rather than stretching the combined-script harness.

Commit hashes created during the session:

- `3a92b27` - Add private pair hidden tests
- Summary entry committed separately after this implementation commit.

### Session 6: Evidence Record Extraction Pipeline

Date: 2026-05-11

Files changed:

- `backend/scripts/extract_evidence.py`
- `backend/src/mira/manager/analytics_routes.py`
- `backend/src/mira/server.py`
- `backend/src/mira/storage/evidence_repository.py`
- `backend/src/mira/storage/pipeline_audit_repository.py`
- `backend/src/mira/storage/schema.sql`
- `backend/src/mira/summarization/summarizer.py`
- `backend/tests/test_extract_evidence_cli.py`
- `backend/tests/test_manager_analytics_extraction.py`
- `backend/tests/test_manager_analytics_routes.py`
- `backend/tests/test_mentor_summarization.py`
- `backend/tests/test_summarization.py`
- `docs/prompts/extract_learning_evidence.md`

Behavior implemented:

- Added the `extract_learning_evidence` prompt for conservative structured session extraction.
- Added `LEARNING_EVIDENCE_OUTPUT_CONFIG` and Pydantic validation for structured LLM output,
  including objective statuses `mastered`, `partial`, `misconception`, `struggling`,
  `not_observed`, and `insufficient_evidence`.
- Reworked `Summarizer.run_pipeline` so the canonical session pipeline now extracts structured
  learning evidence, writes `learning_evidence_events`, records full `pipeline_audit_logs`, and
  saves only a derived Markdown debug summary in `session_summaries`.
- Preserved attribution rules in the prompt and tests: AI persona statements/discoveries and
  hidden-test results do not count as human mastery without HUMAN USER confirmation, explanation,
  application, correction, or rejection.
- Built extraction context from transcript, exercise objective references and success criteria,
  completion criteria, current code snapshot, hidden-test runs, course run/module/material context,
  and scenario description.
- Made reruns append-only: every rerun creates a fresh audit batch and fresh immutable evidence
  events; no prior extraction batch is superseded or deleted.
- Kept legacy Markdown summarization and merge helpers available for direct derived/debug use, but
  removed Markdown profile merging from the canonical `run_pipeline` path.
- Added manager-only extraction debug endpoint:
  `GET /manager/analytics/evidence/{conv_id}/extraction-debug`, returning transcript, extraction
  context, rendered prompt, raw output, parsed output, validation errors, audit logs, evidence
  events, and rendered Markdown debug summary.
- Added CLI utility:
  `uv run python scripts/extract_evidence.py --conv-id <conv_id>`.
- Promoted migrated session/exercise columns into the base schema so tests and fresh databases have
  code snapshots, exercise links, archive fields, hidden message flags, and exercise detail fields
  without relying on migration-only setup.

Tests added or revised:

- Rewrote `backend/tests/test_summarization.py` around structured evidence as canonical behavior:
  output-config pass-through, success audit logging, failed validation audit logging, objective
  references, append-only reruns, hidden/code/completion context, and derived Markdown debug
  rendering.
- Updated `backend/tests/test_manager_analytics_extraction.py` so manager analytics consumes the
  derived debug summary while structured evidence remains canonical.
- Updated `backend/tests/test_mentor_summarization.py` so legacy mentor Markdown template checks
  exercise the helper renderers directly rather than the canonical pipeline.
- Added `backend/tests/test_extract_evidence_cli.py` for CLI-triggered session extraction.
- Extended `backend/tests/test_manager_analytics_routes.py` for the manager extraction debug
  endpoint.

Tests run and results:

- `uv run pytest tests/test_summarization.py tests/test_manager_analytics_extraction.py tests/test_evidence_repository.py tests/test_pipeline_audit_repository.py` - 33 passed initially after the core rewrite.
- `uv run pytest tests/test_summarization.py tests/test_manager_analytics_extraction.py tests/test_extract_evidence_cli.py tests/test_manager_analytics_routes.py::test_extraction_debug_endpoint_returns_audit_and_events` - 29 passed.
- `uv run pytest tests/test_mentor_summarization.py` - 6 passed.
- `uv run pytest tests/test_summarization.py tests/test_manager_analytics_extraction.py tests/test_extract_evidence_cli.py` - 28 passed after tightening enum validation.
- `uv run pytest` - 637 passed, 1 existing coroutine warning in `test_pipeline_trigger.py`.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` - 550 passed. Existing jsdom
  Settings navigation warnings, PreferredNameForm act warnings, and CodeMirror measurement warnings
  still appear but do not fail the suite.
- `git diff --check` - passed.

Known limitations:

- The manager debug UI itself was not expanded in this session; the backend endpoint now exposes
  the artifacts needed for a UI tab/view.
- Derived `student_objective_states` are not rebuilt from evidence events yet; that remains part of
  the later deterministic state/analytics sessions.
- Existing manager analytics tables remain as compatibility/reporting surfaces and still store a
  debug-summary text field, but the canonical learning record is now `learning_evidence_events`.
- Session debug summaries are stored in the legacy `session_summaries` table for existing tools,
  but they are rendered from structured extraction output and are not the source of truth.

Follow-up notes for session 7:

- Build deterministic objective-state derivation from immutable evidence events.
- Point manager reports toward objective/event/state data instead of legacy topic-progress strings.
- Add frontend manager debug controls for the new extraction endpoint, ideally from the existing
  Evidence modal.

Commit hashes created during the session:

- `8f9d217` - Add learning evidence extraction pipeline
- Summary entry committed separately after this implementation commit.

### Session 8: Manager Analytics Rework

Date: 2026-05-11

Files changed:

- `backend/scripts/debug_manager_analytics.py`
- `backend/src/mira/manager/analytics_routes.py`
- `backend/src/mira/manager/analytics_service.py`
- `backend/src/mira/orchestration/chat_service.py`
- `backend/src/mira/server.py`
- `backend/tests/test_manager_analytics_routes.py`
- `backend/tests/test_manager_assistant_chat_service.py`
- `docs/prompts/manager_assistant_persona.md`
- `frontend/src/views/ReportingView.test.tsx`
- `frontend/src/views/ReportingView.tsx`

Behavior implemented:

- Rebuilt manager analytics overview around structured objective reports sourced from
  `learning_evidence_events`, `student_objective_states`, exercise completion records,
  hidden-test runs, and course assignments/objectives.
- Added objective status-by-student rows with stable objective IDs/slugs, latest evidence links,
  full event payloads, and debug links.
- Added objective mastery distribution, misconception frequency by objective, regression cases,
  completion-versus-mastery rows, hidden-test pass/fail summaries, due-date-gated assignment gaps,
  and students needing follow-up by objective.
- Kept legacy topic/profile analytics available as secondary compatibility fields, but manager
  reporting and manager assistant formatting now prefer objective/evidence records.
- Added manager-only objective debug endpoint:
  `GET /manager/analytics/debug/objectives/{objective_id}` with optional `user_id`,
  `exercise_id`, and `at`, returning the source objective, derived state, evidence events, hidden
  test runs, and assignment gate explanations.
- Extended `GET /manager/analytics/overview` with optional `at` for assignment date-gate preview.
- Updated manager assistant tool formatting and prompt guidance to use structured objectives and
  to distinguish functional completion/hidden-test passing from conceptual mastery.
- Updated Reporting UI with objective analytics tables, evidence links, completion-vs-mastery,
  hidden-test summaries, assignment gaps, and row-level raw debug drilldown.
- Added CLI utility:
  `uv run python scripts/debug_manager_analytics.py --course-run <run_slug>`.

Tests added or revised:

- Extended `backend/tests/test_manager_analytics_routes.py` for objective aggregation by stable
  slug/id, freeform topic drift not creating buckets, completion separate from mastery, hidden-test
  pass not implying mastery, regression from derived state/evidence, assignment due-date gates, and
  objective debug source payloads.
- Extended `backend/tests/test_manager_assistant_chat_service.py` so manager assistant tools return
  and format new structured objective data.
- Extended `frontend/src/views/ReportingView.test.tsx` for objective analytics rendering and
  debug drilldown fetch/display behavior while preserving existing navigation/reporting tests.

Tests run and results:

- `uv run pytest tests/test_manager_analytics_routes.py::test_overview_returns_objective_structured_analytics_with_evidence_links tests/test_manager_analytics_routes.py::test_structured_analytics_keep_completion_hidden_tests_and_mastery_separate tests/test_manager_analytics_routes.py::test_assignment_gaps_respect_due_date_gate tests/test_manager_analytics_routes.py::test_objective_debug_endpoint_returns_row_sources` - 4 passed after implementation.
- `uv run pytest tests/test_manager_assistant_chat_service.py` - 4 passed.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- ReportingView.test.tsx` - 5 passed.
- `uv run pytest tests/test_manager_analytics_routes.py tests/test_manager_assistant_chat_service.py tests/test_learning_state_service.py` - 26 passed.
- `python -m py_compile scripts/debug_manager_analytics.py` - passed.
- `git diff --check` - passed.
- `uv run pytest` - 652 passed, 1 existing coroutine warning in `test_profile_repository.py`.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` - 552 passed. Existing jsdom
  Settings navigation warnings, PreferredNameForm act warnings, and CodeMirror measurement warnings
  still appear but do not fail the suite.

Known limitations:

- Assignment-objective linkage is currently inferred through shared course run and module because
  assignments do not yet have an explicit objective-reference field.
- The debug UI shows a raw JSON drilldown payload; richer filtering, layout, and per-artifact tabs
  can be added once real courses produce larger analytics payloads.
- Legacy topic/profile report fields remain present for manager continuity and older tests, but
  they are secondary to the new objective/evidence payload.

Follow-up notes for session 9:

- Import/export should include objective analytics source tables and stable slugs/UIDs so manager
  reports survive course template/run portability.
- Consider adding explicit assignment objective references during import/export schema hardening.
- Consider promoting the objective debug JSON panel into a shared manager debug component with
  tabs for events, derived state, hidden tests, and assignment gates.

Commit hashes created during the session:

- `acf2db8` - Rework manager analytics around objectives

### Session 7: Derived Student State And Mentor Tools

Date: 2026-05-11

Files changed:

- `backend/scripts/derive_student_state.py`
- `backend/src/mira/course/routes.py`
- `backend/src/mira/learning/__init__.py`
- `backend/src/mira/learning/mentor_tools.py`
- `backend/src/mira/learning/state_service.py`
- `backend/src/mira/orchestration/chat_service.py`
- `backend/src/mira/server.py`
- `backend/src/mira/storage/evidence_repository.py`
- `backend/tests/test_course_routes.py`
- `backend/tests/test_derive_student_state_cli.py`
- `backend/tests/test_learning_state_service.py`
- `backend/tests/test_mentor_exercise_tools.py`
- `docs/prompts/mentor_persona.md`
- `docs/prompts/mentor_standalone_persona.md`
- `frontend/src/views/CourseConfigView.test.tsx`
- `frontend/src/views/CourseConfigView.tsx`

Behavior implemented:

- Added `LearningStateService` to deterministically derive current objective state from immutable
  `learning_evidence_events` and persist results into `student_objective_states`.
- Implemented the session 7 state rules: `not_observed` and `insufficient_evidence` do not
  downgrade, `mastered` requires direct positive evidence, regression only occurs after prior
  mastery with direct `misconception`/`struggling` evidence, and latest meaningful evidence is
  tracked.
- Added transition rationale generation for debug views without making evidence events mutable.
- Added evidence repository filters for course runs, recent evidence, and current state listing.
- Added CLI utility:
  `uv run python scripts/derive_student_state.py --user-id <user_id>`.
- Added backend-gated mentor context helpers and mentor standalone tools:
  `get_student_learning_brief`, `get_objective_history`, `get_recent_learning_evidence`,
  `get_current_course_context`, and `get_assignment_context`.
- Loaded a compact current learning brief into mentor standalone system prompts while leaving
  deeper history retrieval to tools.
- Enforced assignment solution visibility in mentor assignment tool output, with explicit
  `withheld_content`/lock-reason payloads before `solution_visible_from`.
- Added manager debug route:
  `GET /courses/{run_slug}/debug/mentor-tools`, which previews mentor course/assignment/brief
  tool output at a selected datetime.
- Extended the manager course configuration debug panel with mentor tool preview controls for
  selected datetime, optional student ID, and optional assignment slug.
- Updated mentor prompts to prefer the short current brief plus retrieval tools and to honor
  backend withheld-content explanations.

Tests added or revised:

- Added `backend/tests/test_learning_state_service.py` for improvement to mastery, regression
  after prior mastery only, non-downgrading weak evidence, high-priority brief ordering, and
  ordered objective history transition rationale.
- Added `backend/tests/test_derive_student_state_cli.py` for CLI-triggered derivation and
  persistence for one student.
- Extended `backend/tests/test_mentor_exercise_tools.py` for mentor initial brief injection and
  `get_objective_history` tool output.
- Extended `backend/tests/test_course_routes.py` for solution release after
  `solution_visible_from`, mentor debug withheld-solution explanations, and date-visible course
  material filtering.
- Extended `frontend/src/views/CourseConfigView.test.tsx` for manager mentor-tool preview display
  of derived state and withheld-content reasons.

Tests run and results:

- `uv run pytest tests/test_learning_state_service.py tests/test_derive_student_state_cli.py` -
  6 passed.
- `uv run pytest tests/test_mentor_exercise_tools.py::test_mentor_initial_brief_includes_high_priority_current_state tests/test_mentor_exercise_tools.py::test_get_objective_history_tool_returns_ordered_timeline` -
  2 passed.
- `uv run pytest tests/test_course_routes.py::test_assignment_context_includes_solution_after_visible_from tests/test_course_routes.py::test_debug_mentor_tool_preview_explains_withheld_assignment_content tests/test_course_routes.py::test_debug_mentor_course_context_returns_only_date_visible_material` -
  3 passed.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- CourseConfigView.test.tsx` -
  9 passed.
- `uv run pytest tests/test_learning_state_service.py tests/test_derive_student_state_cli.py tests/test_mentor_exercise_tools.py tests/test_chat_service_mentor.py tests/test_course_routes.py` -
  39 passed.
- `git diff --check` - passed.
- `uv run pytest` - 648 passed, 1 existing coroutine warning in `test_pipeline_trigger.py`.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` - 551 passed. Existing jsdom
  Settings navigation warnings, PreferredNameForm act warnings, and CodeMirror measurement
  warnings still appear but do not fail the suite.

Known limitations:

- Transition rationale is computed for debug output but not stored in a separate transition table;
  this kept the schema stable while still making derivation explainable.
- Mentor tools require explicit course run/assignment identifiers for course context retrieval;
  automatic course-run selection remains a future product decision.
- Manager debug preview is compact operational tooling inside course configuration rather than a
  dedicated analytics timeline view.

Follow-up notes for session 8:

- Point manager analytics/reporting surfaces at `student_objective_states` and
  `learning_evidence_events` instead of legacy topic-progress fields.
- Consider adding a dedicated manager objective timeline/reporting screen if the compact course
  debug panel becomes too dense.
- If transition rationale needs historical auditability, add an explicit derivation-run/transition
  table rather than mutating evidence events.

Commit hashes created during the session:

- `0447ca3` - Add derived learning state mentor tools

### Session 9: Import/Export Course Packages

Date: 2026-05-11

Files changed:

- `backend/scripts/export_course.py`
- `backend/scripts/import_course.py`
- `backend/src/mira/course/package_export.py`
- `backend/src/mira/course/package_import.py`
- `backend/src/mira/course/routes.py`
- `backend/src/mira/storage/exercise_repository.py`
- `backend/src/mira/storage/schema.sql`
- `backend/tests/test_course_package.py`
- `backend/tests/test_course_routes.py`
- `frontend/src/views/CourseConfigView.test.tsx`
- `frontend/src/views/CourseConfigView.tsx`

Behavior implemented:

- Added ZIP course package export with `course.json`, `materials/`, `assignments/`,
  `exercises/`, and `tests/` entries.
- Exported reusable course content using stable slugs/logical IDs: template/run metadata,
  modules, materials, assignments, objectives, exercises, completion criteria, hidden tests, and
  help/solution policies.
- Kept student sessions, evidence events, derived student state, manager analytics, and private
  student state out of course packages.
- Added package validation with explicit path/message errors for invalid ZIPs, bad
  `course.json`, missing referenced files, duplicate slugs, unsupported format versions, and
  module-reference errors.
- Added safe import preview and execute services. Preview reports creates/conflicts/skips and a
  parse tree; execution creates fresh records only and refuses conflicting imports instead of
  overwriting existing course data.
- Added import options for fresh runs/templates, selected modules, target slug/title, and date
  shifting for new semesters.
- Preserved assignment solution bodies and help policies through round-trip import/export.
- Preserved exercise hidden tests in hidden-test fields/files only, separate from starter code.
- Allowed course exercise slugs to be reused across course runs in the fresh schema so stable
  exercise slugs can travel between semester runs.
- Added manager routes:
  `GET /courses/{run_slug}/package`,
  `POST /courses/packages/preview`, and
  `POST /courses/packages/import`.
- Added CLI utilities:
  `uv run python scripts/export_course.py --course-run <run_slug> --out <path.zip>` and
  `uv run python scripts/import_course.py --package <path.zip> --preview`.
- Extended `CourseConfigView` with package export, ZIP upload, preview, selected-module toggles,
  date shift input, execute import, and validation/conflict display.

Tests added or revised:

- Added `backend/tests/test_course_package.py` for package contents, exclusion of student data,
  validation errors, conflict preview, partial module import, date remapping, and round-trip
  preservation of assignments/objectives/exercises/hidden tests/policies.
- Extended `backend/tests/test_course_routes.py` for manager export/preview/import endpoints.
- Extended `frontend/src/views/CourseConfigView.test.tsx` for package export, import preview
  rendering, happy-path execution, and validation-error display.

Tests run and results:

- `uv run pytest tests/test_course_package.py` - 4 passed.
- `uv run pytest tests/test_course_routes.py::test_manager_can_export_preview_and_import_course_package tests/test_course_package.py` -
  5 passed.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- CourseConfigView.test.tsx` -
  11 passed.
- `uv run pytest tests/test_course_package.py tests/test_course_routes.py tests/test_exercise_repository.py::test_create_persists_scheduled_exercise_fields` -
  15 passed.
- `python -m py_compile scripts/export_course.py scripts/import_course.py` - passed.
- `git diff --check` - passed.
- `uv run pytest` - 657 passed, 1 existing coroutine warning in `test_prompt_loader.py`.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- MainView.test.tsx` -
  46 passed after one full-suite run exposed an existing full-suite-load-only MainView timing
  failure.
- `PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` - 554 passed. Existing jsdom
  Settings export navigation warnings, PreferredNameForm act warnings, and CodeMirror measurement
  warnings still appear but do not fail the suite.

Known limitations:

- Import execution intentionally does not overwrite or delete existing records. Conflicts are
  previewed and returned as blocking errors; destructive merge/overwrite policy should remain a
  future explicit product decision.
- Existing databases created before this session may still have SQLite's old global unique
  constraint on `exercises.slug`; fresh databases use reusable exercise slugs across course runs.
- Package upload uses base64 JSON in the manager route/UI to avoid adding multipart dependencies.

Follow-up notes:

- Consider adding an explicit non-destructive merge mode once instructors have real conflict
  resolution needs.
- If large packages become common, switch import endpoints to multipart or direct ZIP request
  bodies.
- Consider a dedicated package debug page if parse trees become too large for the embedded course
  configuration panel.

Commit hashes created during the session:

- `7414b5a` - Add course package import export

### Session 10: Schema and Repository Foundation

Date: 2026-05-13

Files changed:

- `backend/src/mira/storage/schema.sql`
- `backend/src/mira/storage/sqlite.py`
- `backend/src/mira/storage/course_repository.py`
- `backend/src/mira/course/package_export.py`
- `backend/src/mira/course/package_import.py`
- `backend/tests/test_objective_mastery_criteria.py` (new)
- `backend/tests/test_objective_material_summaries.py` (new)
- `backend/tests/test_course_repository.py`
- `backend/tests/test_course_package.py`

Schema/repo decisions:

- `objective_mastery_criteria`: `UNIQUE(objective_id, position)` enforced; reorder uses a
  two-phase negative-sentinel update to satisfy the constraint atomically.
- `objective_material_summaries`: `ON DELETE CASCADE` from both `course_objectives` and
  `course_materials` (summaries are derived — deletion is expected and matches user expectation).
  `ON DELETE SET NULL` on `criterion_id` so a deleted criterion does not orphan its summaries.
- `success_criteria` column intentionally left in place; later steps will migrate readers.
- `audit_log_id` is nullable in Step 1; Step 3 will set it when the pipeline creates summaries.
- Migration function `migrate_success_criteria_to_rows` is idempotent (skips objectives that
  already have criterion rows) and is exported so tests can call it directly after seeding.
- Package export: criteria serialized as an ordered list; summaries keyed to criteria via
  `criterion_position` (position is stable; DB id is not).
- Package import: creates criteria first preserving `criterion_uid`, then resolves
  `source_material_slug` to the freshly-imported material id. Validator rejects packages where a
  summary references a material slug absent from the manifest.

Behavior implemented:

- Two new SQLite tables with all indexes.
- Async `migrate_success_criteria_to_rows` runs on every `SqliteRepository.connect()` (idempotent).
  Logs a sample of original-vs-parsed criterion labels at INFO on first migration of each process.
- `_parse_legacy_criteria` strips bullet/numbered-list prefixes from the legacy TEXT field.
- `CourseRepository.create_criterion`, `get_criterion`, `get_criterion_by_uid`,
  `list_criteria_for_objective`, `update_criterion`, `delete_criterion`, `reorder_criteria`.
- `CourseRepository.create_summary`, `get_summary`, `get_summary_by_uid`,
  `list_summaries_for_objective`, `list_summaries_for_criterion`, `list_flagged_summaries`,
  `update_summary`, `delete_summary`.
- `CoursePackageExporter._serialize_objective` extended to include `criteria` and `summaries`
  lists per objective.
- `CoursePackageImporter._import_manifest` creates criteria (preserving original UIDs) and
  summaries during objective import.
- `CoursePackageValidator._validate_manifest` checks that each summary's `source_material_slug`
  is present in the package's material list.

Tests added or revised:

- `test_objective_mastery_criteria.py` (9 tests): uid/position assignment, ordered list, partial
  update, reorder permutation, reorder foreign-criterion rejection, cascade-to-null on delete,
  visible_to_persona default and toggle, get_by_uid.
- `test_objective_material_summaries.py` (8 tests): all-fields persistence, default status draft,
  check-constraint rejection for invalid support_status/status, objective list includes
  criterion-specific and overall rows, criterion list excludes overall rows, flagged-summary
  scoping by course run, partial update, delete.
- `test_course_repository.py` extended (3 tests): parse + migrate legacy criteria, migration
  idempotency, skip if pre-seeded.
- `test_course_package.py` extended (3 tests): export shape (criteria list + summaries with
  criterion_position), import round-trip (UID preservation + criterion linkage), missing
  source_material_slug validation error.

Tests run and results:

- `uv run pytest tests/test_objective_mastery_criteria.py tests/test_objective_material_summaries.py` — 17 passed.
- `uv run pytest tests/test_objective_mastery_criteria.py tests/test_objective_material_summaries.py tests/test_course_repository.py tests/test_course_package.py` — 32 passed.
- `uv run pytest` — 460 passed, 15 skipped, 210 errors (all pre-existing Docker-unavailable RuntimeErrors; no new failures).

Known limitations:

- `success_criteria` text column is not dropped; it will be removed once all readers have
  migrated (planned for Step 2 or Step 4).
- `audit_log_id` is always NULL on summaries created in Step 1; the pipeline that sets it is
  Step 3 work.
- Criterion UID is preserved on import by updating the row after creation (a secondary UPDATE
  rather than passing uid through `create_criterion`). This is a minor implementation detail that
  could be cleaned up by adding a `criterion_uid` parameter to `create_criterion`.
- Package importer silently skips summaries whose `source_material_slug` cannot be resolved
  after validation (validation should have caught them, but the import path is defensive).

Follow-up notes for Session 11:

- Step 2: Migrate LLM pipeline callers from reading `success_criteria` text to reading
  `objective_mastery_criteria` rows.
- Step 3: Wire `audit_log_id` when the summarizer or evidence pipeline creates summaries.
- Step 4: Once all readers have been migrated, drop `success_criteria` from the schema.
- Consider adding `criterion_uid` as a first-class parameter to `create_criterion` to avoid the
  post-create UID update during import.
- `list_flagged_summaries` joins on `course_objectives` to scope by `course_run_id`; if this
  becomes a hot path, a partial index on `(status)` filtered to `status = 'flagged'` could help.

Commit hashes created during the session:

- `81b6ffa` - Add objective_mastery_criteria and objective_material_summaries tables
- `4b300db` - Add MasteryCriterion and ObjectiveMaterialSummary repository methods
- `2b531cc` - Include criteria and summaries in course package export/import
- `0fce42f` - Add tests for mastery criteria, summaries, migration, and package round-trip
