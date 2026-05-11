# Course Timeline, Evidence Records, and Debuggable Pipeline Rework Review

Reviewed `.scratch/rework/plan.md`, `.scratch/rework/summary.md`, and the implementation through
`HEAD` (`4d9a0d2`). I verified the summary claims against the code and ran:

- `git diff --check` - passed.
- `cd backend && uv run pytest tests/test_course_routes.py tests/test_learning_state_service.py tests/test_course_package.py` - 19 passed.

Overall assessment: the implementation adds a large amount of useful infrastructure, and many
happy-path tests are meaningful. It is not production ready. The main blockers are backend gates
that can be bypassed, stale derived state, incomplete persistence/analytics for planned evidence
records, and import/export validation that can partially write invalid packages.

## Cross-Session Blocking Findings

1. Student-facing assignment context leaks unreleased assignment prompts.

   `GET /courses/{run_slug}/assignments/{assignment_slug}/context` computes visibility, but still
   returns the full assignment dataclass after only stripping the solution body. If `release_at` is
   in the future, status is `draft`, or the assignment is archived, the response still includes
   `prompt_body` and other assignment fields (`backend/src/mira/course/routes.py:680`-`696`). The
   mentor helper has the right shape and withholds `prompt_body` when invisible, but this public
   authenticated route does not. This violates the planned backend-enforced assignment gates.

   Add tests where a regular user requests a future, draft, and archived assignment context and
   assert `prompt_body` and `solution_body` are withheld, or the route returns 404/403. Reuse
   `learning.mentor_tools.get_assignment_context` or a shared repository method for the route.

2. Students can directly join draft/future/archived exercises by ID.

   The active list is scheduled-filtered, but WebSocket join trusts any supplied `exercise_id` and
   loads it directly for both student and pair-coder sessions (`backend/src/mira/orchestration/chat_service.py:632`-`649`).
   A user who knows or guesses an ID can start unavailable exercise content. This was noted as a
   limitation, but it is a release blocker because the plan calls for backend-enforced availability,
   not list-page-only gating.

   Add WebSocket/join tests for draft, future, expired, and archived exercise IDs. The join path
   should use the same scheduled visibility helper and refuse hidden exercises before storing
   `sessions.exercise_id`.

3. Derived objective states become stale after new evidence.

   `Summarizer.run_pipeline` appends evidence and writes a debug summary, but never invokes
   `LearningStateService.derive_for_student` (`backend/src/mira/summarization/summarizer.py:225`-`266`).
   Separately, `LearningStateService.learning_brief` only derives if no states exist
   (`backend/src/mira/learning/state_service.py:206`-`215`). Once a student has any state row,
   later evidence is ignored by mentor briefs and manager analytics until a manual CLI run happens.

   Add a pipeline or service test where a student is first mastered, then a later misconception is
   extracted, and assert the mentor brief/report shows the regression without manual CLI intervention.
   Better implementation: update derived state synchronously after evidence persistence, or make
   reads derive when latest evidence is newer than the stored state.

4. Hidden-test confidentiality is prompt-only after tool execution.

   Hidden tests are not broadcast as terminal output, which is good. However, the private tool
   returns stdout/stderr to the LLM, and the final LLM text is appended and broadcast without any
   redaction (`backend/src/mira/orchestration/chat_service.py:850`-`866`). The tests assert the
   tool result itself is not automatically broadcast, but they do not simulate the model echoing
   hidden assertions or raw hidden output in its final answer.

   Add a test where `complete_with_tools` returns a final message containing the hidden assertion or
   stderr and assert the backend redacts or blocks it. Better implementation: return a sanitized
   private summary to the model, avoid raw assertions in tool results where possible, and add a
   final-response guard for known hidden-test strings/output.

5. Course/debug datetime parsing can raise on valid mixed timezone inputs.

   Course route `_parse_at` returns naive datetimes when the query omits an offset
   (`backend/src/mira/course/routes.py:46`-`52`), while `is_window_visible` can compare that naive
   `now` to stored aware timestamps (`backend/src/mira/course/visibility.py:8`-`35`). That raises
   `TypeError` instead of returning a debug result. Exercise routes normalize naive `at` to UTC;
   course routes should do the same.

   Add tests for `?at=2026-05-10T12:00` against records stored as `...+00:00`, and for records
   stored as naive timestamps with aware `at`.

6. Manager CRUD and import routes often let database integrity errors become 500s.

   Many routes accept freeform `status`, `content_type`, `slug`, and date strings and call the
   repositories directly. SQLite `CHECK`/`UNIQUE` failures are generally not caught, except for one
   candidate approval path. This affects course records, exercises, and package import. Production
   routes should return 409 for duplicate slugs and 422 for invalid enum/date values.

## Session 1: Course Timeline Schema And Repositories

Implementation quality: good as a first storage foundation. Stable logical IDs/slugs were added,
schema coverage is broad, evidence/state tables exist, and visibility logic is centralized.

Tests: the repository and visibility tests cover useful happy paths: CRUD, scheduled visibility,
solution stripping, audit persistence, append-only repository behavior, and exercise scheduled
fields. They are not just superficial coverage.

Issues and missing tests:

- Timezone handling is under-tested and inconsistent as noted above.
- Assignment gating only has a generic release-window preview plus solution stripping. Due-date
  help policy semantics are stored but not implemented as enforceable behavior.
- Evidence event immutability is repository-level only. Direct SQL can still update rows. That may
  be acceptable for this SQLite app, but it is not truly immutable storage.
- `student_objective_states` supports `not_observed` and `insufficient_evidence`, but later state
  derivation skips rows with only those statuses.

Production readiness: not by itself. It needs normalized datetime handling, clearer route-level
validation/error mapping, and either DB-level immutability or an explicit decision that repository
immutability is sufficient.

Better approach: use typed request models/enums at the API boundary, normalize datetimes to aware
UTC before storage/comparison, and share one assignment visibility/solution gate for repositories,
routes, and mentor tools.

## Session 2: Manager Course/Module UI And Material Input

Implementation quality: the manager course UI and routes are functional and compact. The backend
has the promised manager CRUD routes and debug visibility endpoint. The mentor-tool preview added
later correctly withholds unavailable assignment prompt content.

Tests: backend tests cover manager authorization, CRUD, body preservation, date/policy fields,
debug hidden reasons, locked-solution debug visibility, and post-release solution access. Frontend
tests cover core form submissions and debug rendering. These tests are useful, but they miss the
most important negative gates.

Issues and missing tests:

- The regular authenticated assignment context route leaks unreleased `prompt_body`
  (`backend/src/mira/course/routes.py:680`-`696`). Add regular-user tests for unreleased/draft/
  archived assignments.
- `CourseConfigView` converts every empty string to `null` (`frontend/src/views/CourseConfigView.tsx:223`-`228`).
  Blank `pre_due_help_policy` and `post_due_help_policy` are then sent as `null`
  (`frontend/src/views/CourseConfigView.tsx:386`-`391`), but the backend request model expects
  strings. Creating a normal assignment with blank policies can fail instead of using defaults.
- The UI does not expose course template creation/editing even though the plan emphasizes template
  and run as separate concepts. That may be acceptable for a first operational tool, but it means
  the course-template workflow is backend/API-only.
- Duplicate slugs and invalid status/content-type values are not translated to user-friendly 409/422
  errors.

Production readiness: no. Fix the student-facing assignment context leak and blank-policy form
submission before release.

Better approach: stop using a generic `jsonBody` for all forms. Convert only optional nullable
fields to `null`, omit fields intended to use backend defaults, and preserve empty strings for
policy fields.

## Session 3: LLM Objective Extraction Workflow

Implementation quality: the service correctly uses structured output config, validates candidate
shape, validates source material slugs, writes success/failure audit logs, and stores candidates
for manager review. The CLI and debug endpoint exist.

Tests: the service tests are useful for output-config pass-through, success audit, validation
failure audit, exception audit, and candidate persistence. Route and UI tests cover the basic
trigger/review controls.

Issues and missing tests:

- Candidate review state transitions are not enforced. An approved candidate can later be rejected
  or merged, leaving the already-created approved objective orphaned or semantically contradicted
  (`backend/src/mira/course/routes.py:820`-`862`). Re-approval is only blocked incidentally by
  objective slug uniqueness.
- There is no idempotent approval behavior. Retrying an approve after a network failure can return
  409 instead of the existing approved result.
- Rerunning extraction creates duplicate pending candidates; there is no dedupe or "same slug
  already pending/approved" handling. This may be acceptable temporarily, but production review
  tooling will get noisy quickly.
- Frontend controls remain active for reviewed candidates (`frontend/src/views/CourseConfigView.tsx:457`-`478`),
  making invalid backend transitions easy to trigger.

Production readiness: close for internal experimentation, not ready for real manager workflows.

Better approach: model candidate status transitions explicitly. Allow actions only from `pending`;
make approve idempotent if `approved_objective_id` already exists; disable or hide invalid actions
in the UI; add route tests for approve-then-reject, approve-then-merge, duplicate approval, and
duplicate extraction slugs.

## Session 4: Exercise Redesign And Scheduling

Implementation quality: the exercise API and UI now carry schedule/status fields, objective
references, completion criteria, and private hidden-test fields. Student active-list responses omit
hidden tests. Prompt assembly includes criteria without hidden tests.

Tests: the route tests for scheduled active lists and hidden-test privacy are valuable. Mentor tool
forwarding and frontend save tests are also useful.

Issues and missing tests:

- Direct WebSocket joins bypass schedule gates, as described in the blocking findings.
- Exercise create/update accepts `course_run_id`, `module_id`, and objective slugs without checking
  that the run exists, the module belongs to the run, or the objective slugs are approved for that
  run (`backend/src/mira/exercise/routes.py:335`-`378`, `backend/src/mira/exercise/routes.py:415`-`451`).
  This can break extraction context, package export, analytics, and manager reports.
- The availability repository path no longer requires `is_active` for global exercises
  (`backend/src/mira/storage/exercise_repository.py:373`-`385`). That may be the intended move from
  boolean activation to schedule status, but the UI still shows an "Active" badge and activate/
  deactivate controls. The mixed model is easy to misunderstand and should be either fully
  migrated or clearly defined.
- Debug availability does not surface whether visibility came from schedule-only or legacy active
  state, making the mixed model harder to debug.

Production readiness: not until direct joins and reference validation are fixed.

Better approach: add an exercise-domain validation helper that resolves course run/module/objective
references atomically before insert/update, and use it from both manager routes and mentor-created
exercise tools.

## Session 5: Hidden Pair-Coding Test Tool

Implementation quality: the private tool is scoped to pair-coding sessions with stored hidden
tests, runs against the current code snapshot, persists artifacts, and avoids terminal/chat
broadcast of tool output. The simple Python/Bash harness matches the stated v1 limitation.

Tests: the tests are meaningful for tool availability, current snapshot selection, success/failure,
busy/timeout, persistence, and no automatic terminal/chat leakage.

Issues and missing tests:

- Prompt-only final-output confidentiality is not sufficient, as described above.
- Hidden-test result status names diverge from analytics: the executor writes `runner_error`
  (`backend/src/mira/execution/hidden_tests.py:41`-`49`), while analytics counts `runner_busy`
  and not `runner_error` as a failed run (`backend/src/mira/manager/analytics_service.py:1118`-`1127`).
- The hidden-test tool result includes raw stdout/stderr. If test authors put exact assertions or
  secrets in failure messages, that content is available for accidental disclosure by the persona.
- The combined-script harness is explicitly limited. That is acceptable for v1, but course authors
  need visible documentation that import-style `solution.py` tests are unsupported.

Production readiness: not until final-response leakage is guarded and status enums are consistent.

Better approach: define a shared hidden-test status enum, sanitize tool results sent to the LLM,
and add a final response redaction check using the persisted hidden test body and recent hidden
stdout/stderr as denylisted substrings.

## Session 6: Evidence Record Extraction Pipeline

Implementation quality: structured evidence extraction is a major improvement over Markdown
profiles. The output config, Pydantic validation, audit logging, context assembly, hidden-test
context, strict attribution prompt, append-only event writes, CLI, and debug endpoint are all real
progress.

Tests: the summarization tests are useful and target actual behavior: output config, audit success
and failure, append-only reruns, context inclusion, attribution, and debug rendering.

Issues and missing tests:

- Only `objective_evidence` is persisted to `learning_evidence_events`
  (`backend/src/mira/summarization/summarizer.py:360`-`388`). `freeform_observations`, `anchors`,
  and `open_threads` are only rendered into Markdown (`backend/src/mira/summarization/summarizer.py:417`-`423`).
  The plan called out freeform misconceptions/open threads as evidence-like outputs, and the schema
  allows nullable `objective_id`. They are currently not queryable evidence records.
- Structured evidence extraction does not update derived student state after persisting events.
  Session 7 added derivation, but the canonical pipeline still leaves state stale.
- If an exercise has no approved objective references, `_validate_objective_slugs` prevents any
  objective evidence from being stored. That is conservative, but there is no fallback event type
  for useful unlinked observations.
- Manager analytics extraction still has no pipeline audit log for rendered prompt/raw output/
  parsed output/validation errors, even though the overarching plan says every hidden/asynchronous
  pipeline should leave inspectable artifacts.

Production readiness: the evidence extraction path is solid for linked objectives, but incomplete
as the canonical learning record until non-objective observations and automatic state refresh are
handled.

Better approach: persist non-objective observations as evidence events with `objective_id = NULL`
and a structured `source_json.kind`, or add a separate session observations table. Trigger derived
state rebuild immediately after objective evidence writes.

## Session 7: Derived Student State And Mentor Tools

Implementation quality: the deterministic state transition logic matches the planned core rules
for improvement and regression after mastery. Mentor tools enforce assignment solution locks and
the course-context helper withholds unavailable materials/assignments.

Tests: state-service tests are meaningful for improvement, regression, weak evidence, brief
ordering, and transition rationale. Mentor tool tests cover initial brief and objective history.

Issues and missing tests:

- State freshness is the major blocker. `learning_brief` only derives when there are no existing
  states (`backend/src/mira/learning/state_service.py:206`-`215`), and extraction does not derive
  after writes.
- Objectives with only `not_observed` or `insufficient_evidence` events never get state rows because
  `derive_for_student` skips derived states with no meaningful latest event
  (`backend/src/mira/learning/state_service.py:95`-`105`). Manager distribution includes columns
  for those statuses but will not count them.
- `objective_history` computes transitions from all events but returns the persisted state as-is,
  so the transition timeline can imply a current state that the returned `state` field does not
  reflect.
- Mentor standalone brief generation does not choose a current course run; it aggregates across
  all states. The summary calls this a limitation, and it is acceptable only if product explicitly
  has no active enrollment/run concept yet.

Production readiness: no. Freshness needs to be automatic or checked on read; otherwise mentors
and managers will make decisions from stale state.

Better approach: store a derivation watermark per `(user_id, course_run_id)` or compare max
evidence event ID/timestamp to each state. Re-derive on pipeline completion and on read if stale.
Persist `insufficient_evidence`/`not_observed` rows when those are the only observations for a
targeted objective.

## Session 8: Manager Analytics Rework

Implementation quality: backend overview now returns objective-status rows, mastery distribution,
misconception frequency, regression cases, completion-vs-mastery, hidden-test summaries,
assignment gaps, follow-up rows, and objective debug payloads. The manager assistant prefers the
structured overview.

Tests: backend analytics tests cover important distinctions: objective grouping, no freeform topic
drift, completion separate from mastery, hidden-test pass not implying mastery, regression, due
date gates, and debug source payloads. These tests are useful.

Issues and missing tests:

- Analytics reads `student_objective_states` directly (`backend/src/mira/manager/analytics_service.py:896`-`1008`,
  `backend/src/mira/manager/analytics_service.py:1211`-`1231`) and inherits the stale-state problem.
  It does not derive or check freshness before reporting.
- Hidden test pass/fail summaries ignore `runner_error` because analytics checks `runner_busy`
  instead (`backend/src/mira/manager/analytics_service.py:1118`-`1127`).
- Assignment gaps are inferred by shared course run and module, not explicit assignment-objective
  links. This is documented as a limitation, but it can produce false "gap" rows for unrelated
  module objectives.
- The planned "objective mastery over time" report is not implemented.
- The frontend does not render several backend-provided objective report sections. It renders
  status, distribution, completion-vs-mastery, hidden tests, and assignment gaps
  (`frontend/src/views/ReportingView.tsx:556`-`697`), but not misconception frequency, regression
  cases, or students needing follow-up. Hidden-test UI also omits failed counts even though the
  backend returns them.
- Debug drilldown exists only from status-by-student rows. Completion-vs-mastery, hidden-test, and
  assignment-gap rows do not expose their backend `debug_link`/source payloads in the UI.

Production readiness: not yet. The backend aggregates are promising, but state freshness and UI
coverage need to be fixed before managers can trust the dashboard.

Better approach: make analytics service depend on a state derivation/freshness service, add explicit
assignment objective references, and render every backend objective section with evidence/debug
links.

## Session 9: Import/Export Course Packages

Implementation quality: the package format covers reusable course content and correctly excludes
student sessions/evidence. It preserves materials, assignments, objectives, exercises, hidden
tests, policies, and date shifting on the happy path.

Tests: package tests are useful for expected files, student-data exclusion, round-trip preservation,
partial module import, conflict preview, date remapping, and a bad-ZIP error. They miss malformed
manifest and partial-write cases.

Issues and missing tests:

- Import execution is not transactional. `execute` validates, builds a plan, then writes records
  one by one (`backend/src/mira/course/package_import.py:174`-`183`, `backend/src/mira/course/package_import.py:257`-`401`).
  If a later record fails due to missing fields, bad enum values, bad dates, or database integrity
  errors, earlier template/run/module records remain in the DB.
- Validation is too shallow. It checks format version, duplicate slugs, module references, and
  referenced files (`backend/src/mira/course/package_import.py:93`-`149`), but not required titles,
  exercise kind/title, content type, status enums, datetime parseability, objective reference
  validity, hidden-test language, or import mode. Many invalid packages will preview as valid and
  fail during execution.
- Import `mode` is not validated. Any mode other than `fresh_template` behaves like fresh run for
  default slug purposes (`backend/src/mira/course/package_import.py:235`-`237`, `backend/src/mira/course/package_import.py:265`-`286`).
  The UI always sends `fresh_run` (`frontend/src/views/CourseConfigView.tsx:556`-`563`), so the
  promised create-new-template mode is not actually exposed.
- Package export writes slugs directly into ZIP paths (`backend/src/mira/course/package_export.py:29`-`30`,
  `backend/src/mira/course/package_export.py:67`-`99`) while routes accept arbitrary slug strings.
  Slugs containing `/` or `..` can create unsafe or invalid package paths. Slugs need a strict
  pattern before they are used as package paths.
- Exercises without slugs are silently omitted from export (`backend/src/mira/course/package_export.py:109` onward uses only slugged exercises).
  Since the manager exercise form allows a blank slug, a course package can silently drop exercises.
- The module selection UI cannot represent "select no modules": if every checkbox is unchecked,
  `selected_modules` becomes `null`, which the importer interprets as all modules
  (`frontend/src/views/CourseConfigView.tsx:556`-`563`, `frontend/src/views/CourseConfigView.tsx:817`-`824`).

Production readiness: not yet. Import/export should not be used on valuable course data until
validation is comprehensive and execution is atomic.

Better approach: validate the package into a typed internal model before planning, reject invalid
mode/options, enforce slug regexes at creation time, wrap execution in a transaction, and make
export fail loudly when required stable slugs are missing.

## Additional Findings

- User testing exposed a missing frontend dev proxy for the new course APIs. The backend mounts
  `/courses` and `/course-templates` in `backend/src/mira/server.py`, and `CourseConfigView` calls
  `/courses` directly, but `frontend/vite.config.ts` proxies only `/auth`, `/conversations`,
  `/exercises`, `/export`, `/manager`, `/users`, and `/ws`. In dev, `GET /courses` therefore hits
  Vite and returns the HTML shell, causing `Unexpected token '<'`; `POST /courses` returns 404 from
  Vite, so nothing reaches the backend log. The existing `frontend/src/test/vite-proxy.test.ts`
  documents this exact failure mode but only asserts three prefixes, so it passed while the feature
  was broken.
- TA office-hours completion criteria are not implemented at the planned quality level. The current
  manager UI stores TA topics as one `\n---\n`-delimited string and one global
  `completion_criteria`; backend prompt assembly then appends criteria as an undifferentiated
  manager instruction. There is no per-topic question, no required component list, and no enforced
  objective link for the expected answer components. This cannot reliably support "complete when
  all required points are addressed or shown not-known" semantics.
- The "collaborative course material/objective extraction with the manager assistant" feature is
  not actually accessible through the manager assistant. Objective extraction exists in Course
  Configuration via `/courses/{run_slug}/modules/{module_id}/objective-extraction`, but
  `docs/prompts/manager_assistant_persona.md` describes a read-only analytics assistant and
  `ChatService` only exposes analytics tools to `manager_assistant` conversations.
- Backward-compatibility language was added despite the plan explicitly saying no compatibility
  with old development data is required. The manager assistant prompt tells the model to prefer
  structured fields over "legacy" topic/profile text and to use legacy topic-string/profile context
  as secondary evidence. Manager analytics also contains compatibility fallbacks around old concern
  flags, unified profile text, and topic-string drilldowns. Those paths should be removed rather
  than preserved for an unreleased app.
- The summary document lists Session 8 before Session 7. The commits are in the correct order, but
  the summary order makes review and future handoff harder.
- The debug chain is only partially connected. The system has course visibility debug, candidate
  audit debug, evidence extraction debug, objective debug, and raw JSON UI, but not a cohesive chain
  from course material -> candidate -> approved objective -> exercise -> session -> evidence event
  -> derived state -> report row.
- Several hidden/asynchronous LLM paths remain outside `pipeline_audit_logs`, especially manager
  analytics extraction and manager profile/profile screening. That falls short of the plan's
  debuggability requirement.
- The frontend course configuration view uses a hard-coded default debug datetime
  (`2026-05-10T12:00:00+00:00`), which will become misleading as soon as real course dates differ.

## Recommended Next Work

1. Fix backend gates first: assignment context visibility, WebSocket exercise availability, and
   exercise reference validation.
2. Make evidence-to-state derivation automatic and freshness-aware.
3. Add final-response safeguards for hidden test output.
4. Harden import/export validation and wrap imports in a transaction.
5. Complete manager reporting UI for all returned objective analytics and add debug links to every
   report row.
6. Add negative tests for each issue above; several current tests prove happy paths but not the
   security and data-integrity guarantees the plan requires.
