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
