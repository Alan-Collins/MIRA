CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT UNIQUE NOT NULL,
    -- Nullable: externally-authenticated (Canvas LTI) users have no password and
    -- cannot use password login. A NULL/empty hash means "password login disabled"
    -- (authenticate returns None via the constant-time dummy path).
    hashed_password TEXT,
    role            TEXT NOT NULL CHECK (role IN ('user', 'manager')),
    preferred_name  TEXT,
    mentor_personality TEXT,
    token_version   INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL
);

-- External identity bindings (Canvas LTI 1.3). One row per (issuer, subject) pair,
-- mapping a Platform's stable per-issuer LTI `sub` to a MIRA users.id. Kept separate
-- from users so a single MIRA account could later hold both a password and an LTI
-- identity, and so the users table stays lean. Removed in delete_user's cascade.
CREATE TABLE IF NOT EXISTS user_identities (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    issuer     TEXT NOT NULL,
    subject    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (issuer, subject)
);

CREATE INDEX IF NOT EXISTS idx_user_identities_user
    ON user_identities(user_id);

CREATE TABLE IF NOT EXISTS sessions (
    conv_id             TEXT PRIMARY KEY,
    kind                TEXT NOT NULL,
    parent_conv_id      TEXT,
    user_id             INTEGER REFERENCES users(id),
    created_at          TEXT NOT NULL,
    conversation_title  TEXT,
    code_snapshot_language TEXT,
    code_snapshot_content TEXT,
    exercise_id         INTEGER,
    topic_uid           TEXT,
    archived            INTEGER DEFAULT 0,
    pipeline_status     TEXT,
    -- Why the last summarisation attempt failed, and how many attempts this
    -- session has cost. `pipeline_status='failed'` is terminal — the sweep skips
    -- it — so these are what a manager reads before deciding to retry. Cleared
    -- when the session finally reaches 'complete'.
    pipeline_error      TEXT,
    pipeline_attempts   INTEGER NOT NULL DEFAULT 0,
    last_summarized_message_id INTEGER NOT NULL DEFAULT 0,
    -- For test-out (assessor) sessions: the single objective under assessment
    -- (course_objectives.id). The summarizer anchors extracted evidence to it;
    -- NULL for all other kinds. Plain INTEGER, matching exercise_id's convention.
    testout_objective_id INTEGER,
    -- Manager "test exercise" sessions: is_test_run flags a session launched from
    -- the exercise-config form to preview an exercise. Such sessions skip all
    -- summarization/analytics pipelines and are hidden from other systems.
    -- test_seq is the N in "test_session_N" (per exercise; NULL for non-test).
    is_test_run INTEGER NOT NULL DEFAULT 0,
    test_seq INTEGER,
    -- Student-set "star" on their own session, surfaced in the Exercise History
    -- view. Per-session (not per-exercise); only the owning student toggles it.
    starred INTEGER NOT NULL DEFAULT 0,
    -- Mentor-standalone "learning signal" flag. Mentor sessions are not summarized
    -- by default; the mentor sets this (monotonically) when the chat becomes a
    -- mentor-mentee discussion of course concepts worth scoring. learning_signal
    -- _objective_slugs is a nullable JSON array of objective slugs the mentor named
    -- (unioned across calls) to scope the summarizer; NULL/empty => all active.
    learning_signal INTEGER NOT NULL DEFAULT 0,
    learning_signal_objective_slugs TEXT,
    -- Backstop-sweep "no summarizable signal yet" high-water mark. When the
    -- summarization pipeline is invoked on a wrapped-up/abandoned session that
    -- has too few new turns to summarize, it records max(message id) here so the
    -- sweep stops re-dispatching it every interval. Distinct from
    -- last_summarized_message_id (which means "actually summarized" and gates
    -- exercise-history/analytics): this only means "evaluated, nothing to do."
    -- Self-healing: new messages push max_id past this, re-including the session.
    sweep_settled_message_id INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (parent_conv_id) REFERENCES sessions(conv_id)
);

CREATE TABLE IF NOT EXISTS exercises (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    exercise_uid   TEXT UNIQUE,
    slug           TEXT,
    course_run_id  INTEGER,
    module_id      INTEGER,
    kind           TEXT NOT NULL,
    title          TEXT NOT NULL,
    description    TEXT,
    manager_prompt TEXT,
    topics         TEXT,
    ta_topics_json TEXT NOT NULL DEFAULT '[]',
    status         TEXT NOT NULL DEFAULT 'available'
                   CHECK (status IN ('draft', 'scheduled', 'available', 'archived')),
    available_from TEXT,
    available_until TEXT,
    archived_at    TEXT,
    objective_ids_json TEXT NOT NULL DEFAULT '[]',
    -- Selected subset of each linked objective's mastery criteria this exercise
    -- targets ({slug: [criterion_uid]}). Empty list / absent slug ⇒ all of that
    -- objective's criteria are in scope. Drives which criteria the summarizer
    -- scores for this exercise.
    objective_criteria_uids_json TEXT NOT NULL DEFAULT '{}',
    -- Subset of the exercise's targeted mastery criteria (flat list of
    -- criterion_uids) whose demonstration defines completion. Empty ⇒ legacy
    -- free-text completion (completion_criteria); non-empty ⇒ the exercise is
    -- complete when every listed criterion reaches ≥ `partial` in this
    -- exercise's sessions (computed deterministically, not by the LLM).
    completion_criterion_uids_json TEXT NOT NULL DEFAULT '[]',
    completion_criteria TEXT,
    hidden_tests   TEXT,
    -- predict_run kind only: an ordered list of prediction items the student
    -- works through, each {item_uid, language, code, question}. The runner is the
    -- answer key — no expected output is stored. Empty for every other kind.
    prediction_items_json TEXT NOT NULL DEFAULT '[]',
    -- ai_assisted_dev kind only. The persona is never told what to build, so the
    -- one thing it must be told is how its tool is invoked: fixing the name and
    -- flags here is what lets the hidden checks be authored before the tool
    -- exists, and confines all underspecification to behaviour.
    invocation_contract TEXT,
    -- The points the brief deliberately leaves open, each {point_uid, text}. Given
    -- to the persona (which resolves each one against the student's words) and
    -- never to the student, who has to notice them. Empty for every other kind.
    decision_points_json TEXT NOT NULL DEFAULT '[]',
    -- Completion checks, each {check_uid, label, code}. Structured rather than one
    -- free-text script (unlike `hidden_tests`) because this kind reports a failing
    -- *count* and reveals one label at a time — neither is possible without
    -- per-check granularity. Empty for every other kind.
    hidden_checks_json TEXT NOT NULL DEFAULT '[]',
    -- How many times the student may run the hidden checks. Running their own
    -- probe script against the tool is always unlimited — that is the
    -- interrogation loop. 0 means unlimited submissions.
    submission_limit INTEGER NOT NULL DEFAULT 3,
    -- The manager's own worked solution, kept purely so the authoring form can
    -- rerun the checks against it when the exercise is reopened. Stands in for
    -- the `ai_assisted_dev` tool the persona will build, or the candidate the
    -- `hidden_tests` are tried on — one column, since no kind uses both. Same
    -- trust class as `hidden_checks_json`: manager-only, and reaching neither
    -- the student (StudentExerciseResponse whitelists its fields) nor any
    -- persona prompt.
    reference_solution TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    mode           TEXT,
    focus          TEXT,
    starter_code   TEXT,
    starter_code_language TEXT,
    before_script  TEXT,
    allow_student_reset INTEGER DEFAULT 1,
    persona_names  TEXT,
    created_by_user_id INTEGER REFERENCES users(id),
    target_user_id INTEGER REFERENCES users(id),
    -- Optional per-exercise sandbox resource overrides for data-heavy exercises;
    -- NULL means use the global runner defaults.
    run_mem_limit_mb INTEGER,
    run_timeout_s INTEGER,
    -- The image this exercise's code runs in. Concrete, not inherited at run
    -- time: the authoring form copies the module/section default down at save
    -- (the `language` precedent), so an exercise validated against an image
    -- keeps it until someone deliberately changes it. NULL = default image.
    runner_image_id INTEGER REFERENCES runner_images(id),
    -- "Test exercise" support: is_test_draft marks a scratch row that holds the
    -- manager's in-progress config so a test session can run against it. For a
    -- draft cloned from an already-saved exercise, test_draft_source_id points at
    -- that parent exercise; NULL for a brand-new exercise's own draft. Test-draft
    -- rows are excluded from the manager exercise list and all student-facing lists.
    is_test_draft INTEGER NOT NULL DEFAULT 0,
    test_draft_source_id INTEGER,
    -- Set on a course exercise a manager promoted from a mentor-authored one,
    -- pointing back at that student's original. Promotion copies rather than
    -- re-owns (the student's sessions and evidence key on their exercise's id),
    -- so this is the only record that the two are the same exercise: it marks
    -- the source as already adopted, and names the student whose copy of the
    -- course version is archived on sight. Same direction as
    -- `test_draft_source_id` — the derived row points at its origin.
    promoted_from_exercise_id INTEGER REFERENCES exercises(id),
    -- Sections and modules, by slug ({"sections": [...], "modules": [...]}),
    -- whose started objectives this exercise's sessions are scored against only
    -- when the transcript shows them. `{}` = the default: the sections of the
    -- targeted objectives, or the exercise's own section when it targets none.
    evidence_scope_json TEXT NOT NULL DEFAULT '{}'
    -- NOTE: (course_run_id, slug) is unique for real (non-draft, non-user-scoped)
    -- exercises. That index is created in sqlite.py's post-connect setup, not
    -- here, because this file runs on every connect and a database that already
    -- holds duplicates must still open. See _create_exercise_slug_index.
);

-- Data files attached to an exercise. Bytes live on disk at
-- <data_files_dir>/<exercise_id>/<filename>; only metadata is stored here.
CREATE TABLE IF NOT EXISTS exercise_files (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    exercise_id    INTEGER NOT NULL,
    filename       TEXT NOT NULL,
    size_bytes     INTEGER NOT NULL,
    content_sha256 TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    UNIQUE (exercise_id, filename),
    FOREIGN KEY (exercise_id) REFERENCES exercises(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_exercise_files_exercise
    ON exercise_files(exercise_id);

-- The file listing a student finds in the sandbox working directory: the
-- mounted data files above *plus* whatever before_script creates there. Only
-- knowable by running the setup script, so it is derived at authoring time and
-- cached here (never computed on a student's chat turn).
--   files_json   derived listing, [{name, size_bytes, is_dir}]
--   notes_json   manager-authored one-line purposes, {filename: note}; these are
--                authored, so they survive every recompute of files_json
--   status       'ok' when the probe succeeded, 'unknown' when it could not run
--                (a failing before_script, no Docker) — an empty listing and an
--                unknown one mean very different things to an author
--   fingerprint  identity of the inputs (before_script + data-file hashes) the
--                listing was computed from, so a save can skip a redundant run
CREATE TABLE IF NOT EXISTS exercise_sandbox_listings (
    exercise_id    INTEGER PRIMARY KEY,
    files_json     TEXT NOT NULL DEFAULT '[]',
    notes_json     TEXT NOT NULL DEFAULT '{}',
    status         TEXT NOT NULL DEFAULT 'unknown'
                   CHECK (status IN ('ok', 'unknown')),
    fingerprint    TEXT NOT NULL DEFAULT '',
    computed_at    TEXT NOT NULL,
    FOREIGN KEY (exercise_id) REFERENCES exercises(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS course_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    template_uid TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS course_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uid TEXT NOT NULL UNIQUE,
    template_id INTEGER,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    starts_at TEXT,
    ends_at TEXT,
    timezone TEXT NOT NULL DEFAULT 'America/New_York',
    published INTEGER NOT NULL DEFAULT 0,
    published_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (template_id) REFERENCES course_templates(id)
);

CREATE TABLE IF NOT EXISTS course_sections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    section_uid TEXT NOT NULL UNIQUE,
    course_run_id INTEGER NOT NULL,
    slug TEXT NOT NULL,
    title TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    -- Default code language for exercises authored under this section. Concrete
    -- value; the exercise form copies it down as the starter-code default (a
    -- module may override it, an exercise may then override the module). Sections
    -- are already used as language groupings (e.g. "Bash", "Python").
    language TEXT NOT NULL DEFAULT 'python',
    -- Default sandbox image for exercises authored under this section, mirroring
    -- `language` above: a concrete value the exercise form copies down (a module
    -- may override it, an exercise may then override the module). NULL means the
    -- deployment-wide default image.
    runner_image_id INTEGER REFERENCES runner_images(id),
    UNIQUE(course_run_id, slug),
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id)
);

-- A module always belongs to a section (a named, ordered group of modules within
-- a run — e.g. "Bash", "Python"). Sections drive the student collapse UI and scope
-- the summarizer's secondary-objective set (see _tiered_objectives_for_exercise).
CREATE TABLE IF NOT EXISTS course_modules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    module_uid TEXT NOT NULL UNIQUE,
    course_run_id INTEGER NOT NULL,
    section_id INTEGER NOT NULL,
    slug TEXT NOT NULL,
    title TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    starts_at TEXT,
    ends_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    -- Optional per-module language override; NULL means inherit the section's
    -- language. Only set when a section deliberately mixes languages.
    language TEXT,
    -- Optional per-module sandbox image override; NULL means inherit the
    -- section's image. Same rule as `language` directly above.
    runner_image_id INTEGER REFERENCES runner_images(id),
    UNIQUE(course_run_id, slug),
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id),
    FOREIGN KEY (section_id) REFERENCES course_sections(id)
);

CREATE TABLE IF NOT EXISTS course_materials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    material_uid TEXT NOT NULL UNIQUE,
    course_run_id INTEGER NOT NULL,
    module_id INTEGER,
    slug TEXT NOT NULL,
    title TEXT NOT NULL,
    content_type TEXT NOT NULL CHECK (content_type IN ('markdown', 'text')),
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('draft', 'scheduled', 'available', 'archived')),
    available_from TEXT,
    available_until TEXT,
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(course_run_id, slug),
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id),
    FOREIGN KEY (module_id) REFERENCES course_modules(id)
);

CREATE TABLE IF NOT EXISTS course_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assignment_uid TEXT NOT NULL UNIQUE,
    course_run_id INTEGER NOT NULL,
    module_id INTEGER,
    slug TEXT NOT NULL,
    title TEXT NOT NULL,
    prompt_body TEXT NOT NULL,
    solution_body TEXT,
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('draft', 'scheduled', 'available', 'archived')),
    release_at TEXT,
    due_at TEXT,
    solution_visible_from TEXT,
    pre_due_help_policy TEXT NOT NULL DEFAULT '',
    post_due_help_policy TEXT NOT NULL DEFAULT '',
    -- Short manager-written description; how the mentor tells assignments apart.
    synopsis TEXT NOT NULL DEFAULT '',
    -- Other names students use for it ("Exercise 4", "HW4"), as a JSON list.
    aliases_json TEXT NOT NULL DEFAULT '[]',
    archived_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(course_run_id, slug),
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id),
    FOREIGN KEY (module_id) REFERENCES course_modules(id)
);

CREATE TABLE IF NOT EXISTS course_objectives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    objective_uid TEXT NOT NULL UNIQUE,
    course_run_id INTEGER NOT NULL,
    module_id INTEGER NOT NULL,
    slug TEXT NOT NULL,
    label TEXT NOT NULL,
    description TEXT,
    source TEXT NOT NULL DEFAULT 'manual',
    status TEXT NOT NULL DEFAULT 'approved'
        CHECK (status IN ('candidate', 'approved', 'rejected', 'merged')),
    practice_excluded INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(course_run_id, slug),
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id),
    FOREIGN KEY (module_id) REFERENCES course_modules(id)
);

CREATE TABLE IF NOT EXISTS objective_extraction_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    candidate_uid TEXT NOT NULL UNIQUE,
    course_run_id INTEGER NOT NULL,
    module_id INTEGER,
    material_id INTEGER,
    slug TEXT NOT NULL,
    label TEXT NOT NULL,
    description TEXT,
    criteria_json TEXT NOT NULL DEFAULT '[]',
    rationale TEXT,
    seed_origin_json TEXT,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'merged')),
    approved_objective_id INTEGER,
    source_material_slugs_json TEXT NOT NULL DEFAULT '[]',
    audit_log_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id),
    FOREIGN KEY (module_id) REFERENCES course_modules(id),
    FOREIGN KEY (material_id) REFERENCES course_materials(id),
    FOREIGN KEY (approved_objective_id) REFERENCES course_objectives(id),
    FOREIGN KEY (audit_log_id) REFERENCES pipeline_audit_logs(id)
);

CREATE TABLE IF NOT EXISTS pipeline_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    audit_uid TEXT NOT NULL UNIQUE,
    pipeline_name TEXT NOT NULL,
    entity_type TEXT,
    entity_id TEXT,
    conv_id TEXT,
    user_id INTEGER REFERENCES users(id),
    model TEXT,
    label TEXT,
    rendered_prompt TEXT,
    input_json TEXT,
    output_config_json TEXT,
    raw_output TEXT,
    parsed_output_json TEXT,
    validation_error TEXT,
    screener_result_json TEXT,
    -- Identifiers the extractor emitted that could not be resolved back to a row.
    -- Written after the fact (the log row is created before persistence runs), and
    -- present-but-empty on a clean pass so a zero is distinguishable from a run
    -- that predates the counting.
    unresolved_ids_json TEXT,
    status TEXT NOT NULL CHECK (status IN ('started', 'succeeded', 'failed')),
    duration_ms INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS learning_evidence_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_uid TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    course_run_id INTEGER,
    objective_id INTEGER,
    criterion_id INTEGER,
    exercise_id INTEGER,
    conv_id TEXT,
    session_id TEXT,
    status TEXT NOT NULL,
    evidence_kind TEXT NOT NULL,
    evidence_excerpt TEXT NOT NULL,
    interpretation TEXT NOT NULL,
    confidence TEXT NOT NULL CHECK (confidence IN ('low', 'medium', 'high')),
    source_json TEXT NOT NULL DEFAULT '{}',
    resolves_event_uid TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id),
    FOREIGN KEY (objective_id) REFERENCES course_objectives(id),
    FOREIGN KEY (criterion_id) REFERENCES objective_mastery_criteria(id),
    FOREIGN KEY (exercise_id) REFERENCES exercises(id)
);

CREATE TABLE IF NOT EXISTS student_objective_states (
    user_id INTEGER NOT NULL REFERENCES users(id),
    course_run_id INTEGER NOT NULL,
    objective_id INTEGER NOT NULL,
    current_status TEXT NOT NULL,
    trend TEXT NOT NULL,
    latest_evidence_event_id INTEGER,
    mastered_at TEXT,
    regressed_at TEXT,
    -- 1 when the objective's current (partial) state rests on a mentor-assisted
    -- mastery demonstration that was capped pending an unassisted re-demonstration
    -- (true when >=1 of its criteria carries the flag). Derived, cache-only.
    pending_unassisted INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, course_run_id, objective_id),
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id),
    FOREIGN KEY (objective_id) REFERENCES course_objectives(id),
    FOREIGN KEY (latest_evidence_event_id) REFERENCES learning_evidence_events(id)
);

-- Derived per-criterion mastery state (the rubric ledger). Mirrors
-- student_objective_states one level finer: objective status is rolled up from
-- these rows in LearningStateService. PK is (user, run, criterion); objective_id
-- is denormalized for convenient grouping/joins.
CREATE TABLE IF NOT EXISTS student_criterion_states (
    user_id INTEGER NOT NULL REFERENCES users(id),
    course_run_id INTEGER NOT NULL,
    objective_id INTEGER NOT NULL,
    criterion_id INTEGER NOT NULL,
    current_status TEXT NOT NULL,
    trend TEXT NOT NULL,
    latest_evidence_event_id INTEGER,
    mastered_at TEXT,
    regressed_at TEXT,
    -- 1 when this criterion's current (partial) state was set by a mentor-assisted
    -- mastery demonstration capped pending an unassisted re-demonstration. Cleared
    -- once the student demonstrates it unassisted. Derived, cache-only.
    pending_unassisted INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, course_run_id, criterion_id),
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id),
    FOREIGN KEY (objective_id) REFERENCES course_objectives(id),
    FOREIGN KEY (criterion_id) REFERENCES objective_mastery_criteria(id) ON DELETE CASCADE,
    FOREIGN KEY (latest_evidence_event_id) REFERENCES learning_evidence_events(id)
);

CREATE INDEX IF NOT EXISTS idx_criterion_states_user_run
    ON student_criterion_states(user_id, course_run_id);
CREATE INDEX IF NOT EXISTS idx_criterion_states_objective
    ON student_criterion_states(user_id, course_run_id, objective_id);

-- First-class home for off-rubric learning signal: durable learner anchors
-- (e.g. "knows Rust") and misconceptions/open threads that don't map onto a
-- single objective criterion. Scope is nullable at every level: anchors usually
-- sit at the course-run level (module/objective/criterion NULL); a misconception
-- may tag an objective or criterion, or float free.
CREATE TABLE IF NOT EXISTS student_learning_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_uid TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    course_run_id INTEGER,
    module_id INTEGER,
    objective_id INTEGER,
    criterion_id INTEGER,
    kind TEXT NOT NULL CHECK (kind IN ('anchor', 'misconception', 'open_thread', 'observation')),
    body TEXT NOT NULL,
    evidence_excerpt TEXT,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'resolved')),
    conv_id TEXT,
    session_id TEXT,
    source_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id),
    FOREIGN KEY (module_id) REFERENCES course_modules(id),
    FOREIGN KEY (objective_id) REFERENCES course_objectives(id),
    FOREIGN KEY (criterion_id) REFERENCES objective_mastery_criteria(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_learning_notes_user
    ON student_learning_notes(user_id, course_run_id);
CREATE INDEX IF NOT EXISTS idx_learning_notes_kind
    ON student_learning_notes(user_id, kind, status);

-- Per-student opt-outs: a student dismisses an objective they don't want to
-- review. Mirrors the manager-level course_objectives.practice_excluded flag but
-- scoped to one student; reversible by deleting the row. Gated by the
-- student_objective_optout_enabled system-config flag.
CREATE TABLE IF NOT EXISTS student_objective_optouts (
    user_id INTEGER NOT NULL REFERENCES users(id),
    objective_id INTEGER NOT NULL REFERENCES course_objectives(id),
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, objective_id)
);

CREATE TABLE IF NOT EXISTS hidden_test_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uid TEXT NOT NULL UNIQUE,
    conv_id TEXT NOT NULL,
    exercise_id INTEGER NOT NULL,
    user_id INTEGER REFERENCES users(id),
    code_snapshot TEXT NOT NULL,
    test_code TEXT NOT NULL,
    stdout TEXT NOT NULL DEFAULT '',
    stderr TEXT NOT NULL DEFAULT '',
    exit_code INTEGER NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (exercise_id) REFERENCES exercises(id)
);

-- One row per Run in an ai_assisted_dev session: the student's probe script and
-- what it printed. The student never reads the tool's source, so this is their
-- experiment record — a hypothesis turned into bash, and the result that
-- answered it — and the primary evidence the extractor scores.
--
-- NULL script/stdout/stderr mean "byte-identical to the previous run", never
-- "empty" (empty output is stored as ''). Adjacent repeats are common and cost
-- almost nothing this way, while a re-run whose *output* changed still stores
-- it, because that is the only trace of a nondeterminism finding.
CREATE TABLE IF NOT EXISTS probe_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_uid TEXT NOT NULL UNIQUE,
    conv_id TEXT NOT NULL,
    exercise_id INTEGER NOT NULL,
    user_id INTEGER REFERENCES users(id),
    seq INTEGER NOT NULL,
    script TEXT,
    args TEXT NOT NULL DEFAULT '',
    exit_code INTEGER NOT NULL,
    stdout TEXT,
    stderr TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (exercise_id) REFERENCES exercises(id)
);

CREATE INDEX IF NOT EXISTS idx_probe_runs_conv ON probe_runs(conv_id, seq);

CREATE TABLE IF NOT EXISTS messages (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id      TEXT NOT NULL,
    role         TEXT NOT NULL,
    content      TEXT NOT NULL,
    ts           TEXT NOT NULL,
    hidden       INTEGER NOT NULL DEFAULT 0,
    -- JSON content-block list for structured turns (assistant tool_use /
    -- user tool_result). NULL for ordinary text turns, whose text lives in
    -- `content`. Lets the full tool exchange replay each turn so prompt
    -- caching covers it.
    content_json TEXT,
    FOREIGN KEY (conv_id) REFERENCES sessions(conv_id)
);

CREATE INDEX IF NOT EXISTS idx_messages_conv_id ON messages(conv_id);
CREATE INDEX IF NOT EXISTS idx_sessions_parent  ON sessions(parent_conv_id);

CREATE TABLE IF NOT EXISTS system_config (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS session_summaries (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id      TEXT NOT NULL,
    user_id      INTEGER NOT NULL REFERENCES users(id),
    persona_name TEXT NOT NULL,
    session_id   TEXT NOT NULL,
    summary_text TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    FOREIGN KEY (conv_id) REFERENCES sessions(conv_id)
);

CREATE INDEX IF NOT EXISTS idx_session_summaries_user_persona
    ON session_summaries(user_id, persona_name);

CREATE TABLE IF NOT EXISTS objective_mastery_criteria (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    criterion_uid TEXT NOT NULL UNIQUE,
    objective_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    label TEXT NOT NULL,
    verb TEXT NOT NULL DEFAULT 'literal',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (objective_id, position),
    FOREIGN KEY (objective_id) REFERENCES course_objectives(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_obj_mastery_criteria_objective
    ON objective_mastery_criteria(objective_id);

CREATE TABLE IF NOT EXISTS objective_material_summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    summary_uid TEXT NOT NULL UNIQUE,
    objective_id INTEGER NOT NULL,
    criterion_id INTEGER,
    summary_body TEXT NOT NULL,
    source_material_id INTEGER NOT NULL,
    source_anchor TEXT,
    support_status TEXT NOT NULL CHECK (support_status IN
        ('supported', 'weak', 'unsupported')),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN
        ('draft', 'approved', 'flagged')),
    audit_log_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (objective_id) REFERENCES course_objectives(id) ON DELETE CASCADE,
    FOREIGN KEY (criterion_id) REFERENCES objective_mastery_criteria(id) ON DELETE SET NULL,
    FOREIGN KEY (source_material_id) REFERENCES course_materials(id) ON DELETE CASCADE,
    FOREIGN KEY (audit_log_id) REFERENCES pipeline_audit_logs(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_obj_material_summaries_objective
    ON objective_material_summaries(objective_id);
CREATE INDEX IF NOT EXISTS idx_obj_material_summaries_criterion
    ON objective_material_summaries(criterion_id);
CREATE INDEX IF NOT EXISTS idx_obj_material_summaries_status
    ON objective_material_summaries(status);

-- Precise character spans into a material body that carry an objective's (or
-- criterion's) evidence, resolved from LLM-emitted boundary quotes. Decouples
-- retrieval granularity from the material's own heading structure: one summary may
-- own several spans, possibly disjoint. Cascades off the owning summary, so a
-- reindex (delete + recreate summaries) clears stale spans automatically.
CREATE TABLE IF NOT EXISTS objective_material_spans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    span_uid TEXT NOT NULL UNIQUE,
    summary_id INTEGER NOT NULL,
    source_material_id INTEGER NOT NULL,
    start_quote TEXT NOT NULL,
    end_quote TEXT NOT NULL,
    span_start INTEGER NOT NULL,
    span_end INTEGER NOT NULL,
    method TEXT NOT NULL,
    score REAL NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (summary_id) REFERENCES objective_material_summaries(id) ON DELETE CASCADE,
    FOREIGN KEY (source_material_id) REFERENCES course_materials(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_obj_material_spans_summary
    ON objective_material_spans(summary_id);

-- Manager-authored "must-cover" seeds fed into objective extraction. A seed is either an
-- objective (optionally with child criterion seeds, linked via parent_seed_uid) or an
-- unparented criterion (parent_seed_uid NULL) the extractor must place under a best-fit
-- objective. Scoped to a module so re-running extraction reuses them.
CREATE TABLE IF NOT EXISTS objective_seeds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    seed_uid TEXT NOT NULL UNIQUE,
    course_run_id INTEGER NOT NULL,
    module_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('objective', 'criterion')),
    label TEXT NOT NULL,
    description TEXT,
    parent_seed_uid TEXT,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (module_id) REFERENCES course_modules(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_objective_seeds_module
    ON objective_seeds(module_id);

-- Section-router digests of an assignment's prompt (and, gated, its solution). Each
-- digest decides per section whether to preserve the instructor's wording verbatim
-- (task / submission instructions) or compress it to a topic summary (lengthy
-- motivational background), and links the assignment to the objectives it assesses.
-- One row per (assignment, target); regenerated by re-indexing.
CREATE TABLE IF NOT EXISTS assignment_digests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    digest_uid TEXT NOT NULL UNIQUE,
    assignment_id INTEGER NOT NULL,
    target TEXT NOT NULL CHECK (target IN ('prompt', 'solution')),
    overview TEXT NOT NULL DEFAULT '',
    assessed_objective_slugs_json TEXT NOT NULL DEFAULT '[]',
    sections_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'flagged')),
    audit_log_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    -- sha256 of the body this digest was built from; a mismatch marks it stale.
    source_hash TEXT,
    UNIQUE (assignment_id, target),
    FOREIGN KEY (assignment_id) REFERENCES course_assignments(id) ON DELETE CASCADE,
    FOREIGN KEY (audit_log_id) REFERENCES pipeline_audit_logs(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_assignment_digests_assignment
    ON assignment_digests(assignment_id);

CREATE TABLE IF NOT EXISTS user_exercise_state (
    user_id        INTEGER NOT NULL REFERENCES users(id),
    exercise_id    INTEGER NOT NULL,
    topic_uid      TEXT    NOT NULL DEFAULT '',
    status         TEXT    NOT NULL CHECK (status IN ('not_started', 'in_progress', 'finished')),
    archived_at    TEXT,
    pinned         INTEGER NOT NULL DEFAULT 0,
    display_title  TEXT,
    manual_status  TEXT CHECK (manual_status IS NULL OR manual_status IN ('not_started', 'in_progress', 'finished')),
    -- Highest learning-evidence event id whose "Review suggested" flag the student
    -- has cleared (via dismiss or by opening a mentor review) for this exercise.
    -- The badge shows only when a newer event id exists. Parent row (topic_uid='').
    review_flag_cleared_event_id INTEGER NOT NULL DEFAULT 0,
    updated_at     TEXT    NOT NULL,
    PRIMARY KEY (user_id, exercise_id, topic_uid),
    FOREIGN KEY (exercise_id) REFERENCES exercises(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_user_exercise_state_user
    ON user_exercise_state(user_id);

CREATE TABLE IF NOT EXISTS issue_reports (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    -- Nullable: conversation-scoped reports (e.g. a mentor chat) have no exercise.
    exercise_id INTEGER,
    conv_id     TEXT,
    topic_uid   TEXT,
    title       TEXT NOT NULL,
    description TEXT,
    read_at     TEXT,
    created_at  TEXT NOT NULL,
    FOREIGN KEY (exercise_id) REFERENCES exercises(id) ON DELETE CASCADE,
    FOREIGN KEY (conv_id) REFERENCES sessions(conv_id)
);

CREATE INDEX IF NOT EXISTS idx_issue_reports_created_at
    ON issue_reports(created_at);
CREATE INDEX IF NOT EXISTS idx_issue_reports_read_at
    ON issue_reports(read_at);
CREATE INDEX IF NOT EXISTS idx_issue_reports_user_id
    ON issue_reports(user_id);

CREATE TABLE IF NOT EXISTS user_shared_exercises (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          INTEGER NOT NULL REFERENCES users(id),
    exercise_id      INTEGER NOT NULL,
    topic_uid        TEXT,
    conv_id          TEXT,
    shared_at        TEXT NOT NULL,
    consumed_at      TEXT,
    consumed_conv_id TEXT,
    FOREIGN KEY (exercise_id) REFERENCES exercises(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_user_shared_exercises_user_pending
    ON user_shared_exercises(user_id, consumed_at);

-- Per-user token accounting, one row per (user, date, model, label, batch).
--
-- `date` is a LOCAL calendar date in the deployment's usage timezone (config
-- key `usage_timezone`), not a UTC date: a student's day and week roll over at
-- their own midnight, and a row is the finest grain this table has, so the
-- boundary is decided at record time. See mira/usage/periods.py.
--
-- `batch` marks tokens billed through a provider's batch API, which prices at
-- its own (usually halved) rates. It is part of the primary key because the two
-- sides must not merge into one row — the spend calculation prices them apart.
CREATE TABLE IF NOT EXISTS llm_usage (
    user_id               INTEGER NOT NULL REFERENCES users(id),
    date                  TEXT NOT NULL,
    model                 TEXT NOT NULL DEFAULT '',
    label                 TEXT NOT NULL DEFAULT '',
    batch                 INTEGER NOT NULL DEFAULT 0,
    input_tokens          INTEGER NOT NULL DEFAULT 0,
    output_tokens         INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens     INTEGER NOT NULL DEFAULT 0,
    cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, date, model, label, batch)
);

-- Human-labelled calibration rows for the evidence-extractor agreement loop.
-- Deliberately NOT keyed by users.id and NOT FK'd to sessions: a label is an
-- offline analysis artifact authored by an instructor (free-text `labeller`),
-- with its own lifecycle independent of student data, retention purges, and the
-- W8 user-deletion cascade. Keyed by objective_slug (always present) rather than
-- objective_id (nullable for events with no resolved objective).
CREATE TABLE IF NOT EXISTS calibration_labels (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id        TEXT NOT NULL,
    objective_id   INTEGER,
    objective_slug TEXT NOT NULL,
    labeller       TEXT NOT NULL,
    human_status   TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    UNIQUE (conv_id, objective_slug, labeller)
);

-- AI "module review": a manager-triggered background review of one module. Each review
-- runs a fixed catalog of checks (deterministic / aggregated / one AI check) whose
-- per-check progress lives in check_status_json; findings hang off it.
CREATE TABLE IF NOT EXISTS module_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    review_uid TEXT NOT NULL UNIQUE,               -- rev_<hex>
    course_run_id INTEGER NOT NULL,
    module_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'complete', 'partial', 'failed')),
    -- Per-check progress, updated as each check finishes:
    -- {"criterion_lint": {"status": "succeeded"}, "exercise_evidence": {"status": "failed", "error": "..."}}
    -- per-check status values: pending | succeeded | failed | skipped
    check_status_json TEXT NOT NULL DEFAULT '{}',
    model TEXT,
    error TEXT,                                    -- top-level failure (crash before any check)
    triggered_by_user_id INTEGER REFERENCES users(id),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (course_run_id) REFERENCES course_runs(id),
    FOREIGN KEY (module_id) REFERENCES course_modules(id)
);
CREATE INDEX IF NOT EXISTS idx_module_reviews_module
    ON module_reviews(module_id, started_at);

CREATE TABLE IF NOT EXISTS module_review_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_uid TEXT NOT NULL UNIQUE,              -- find_<hex>
    review_id INTEGER NOT NULL,
    check_code TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('deterministic', 'aggregated', 'ai')),
    severity TEXT NOT NULL CHECK (severity IN ('high', 'medium', 'low')),
    title TEXT NOT NULL,                           -- one-line summary
    explanation TEXT NOT NULL,                     -- "why it matters", markdown
    -- Affected entities: [{"type":"objective","uid":"objective_ab12","label":"..."}]
    -- uid + label SNAPSHOT (not FK) so the report stays readable after entity deletion.
    entity_refs_json TEXT NOT NULL DEFAULT '[]',
    proposed_resolution TEXT,                      -- human-readable proposal, markdown
    fix_kind TEXT,                                 -- NULL = no machine-applicable fix
    fix_payload_json TEXT,                         -- handler args incl. precondition snapshots
    fingerprint TEXT NOT NULL,                     -- suppression identity (§4)
    state TEXT NOT NULL DEFAULT 'open'
        CHECK (state IN ('open', 'resolved', 'accepted', 'applied', 'suppressed')),
    applied_result_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (review_id) REFERENCES module_reviews(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_module_review_findings_review
    ON module_review_findings(review_id);

-- Per-module "accepted / won't fix" store. A row here makes any future finding whose
-- fingerprint matches land as state='suppressed' instead of 'open'.
CREATE TABLE IF NOT EXISTS module_review_suppressions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    module_id INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    check_code TEXT NOT NULL,                      -- denormalized for the management list
    title TEXT NOT NULL,                           -- snapshot of the accepted finding's title
    source_finding_uid TEXT,                       -- provenance only; NOT an FK (review may be deleted)
    created_by_user_id INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    UNIQUE (module_id, fingerprint),
    FOREIGN KEY (module_id) REFERENCES course_modules(id)
);

-- Canvas LTI 1.3 platform registrations (Session 01). One row per Canvas
-- deployment: the OIDC issuer + client_id + deployment_id triple that identifies
-- a launch, plus the platform's auth/token/JWKS endpoints. audience is the token
-- endpoint's expected `aud` for later service calls (nullable). context_id is the
-- mapped Canvas course (nullable; single-course MVP resolves runs[0]). The unique
-- triple makes env-seeding idempotent across restarts.
CREATE TABLE IF NOT EXISTS lti_registrations (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    issuer         TEXT NOT NULL,
    client_id      TEXT NOT NULL,
    deployment_id  TEXT NOT NULL,
    auth_login_url TEXT NOT NULL,
    token_url      TEXT NOT NULL,
    key_set_url    TEXT NOT NULL,
    audience       TEXT,
    context_id     TEXT,
    created_at     TEXT NOT NULL,
    UNIQUE (issuer, client_id, deployment_id)
);

-- Deferred LLM work submitted to a provider's batch API. One row per submitted
-- batch (not per item): a batch fans out to many items, each carrying the
-- caller's own `custom_id` inside payload_json.
--
-- The provider's batch id is the durable handle — polling has to survive a
-- server restart, so an in-process handle would strand the job. `kind` names the
-- pipeline that queued the work so the poller can route results back to it, and
-- so the manager UI can report turnaround per pipeline.
--
-- Timing: submitted_at/completed_at bracket the provider-side turnaround the
-- manager stats element reports (median / p90 / max). completed_at is set once,
-- when the batch first reaches a terminal state.
CREATE TABLE IF NOT EXISTS llm_batch_jobs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id       TEXT NOT NULL UNIQUE,           -- provider-side id
    provider       TEXT NOT NULL,
    kind           TEXT NOT NULL,                  -- 'session_summary' | ...
    status         TEXT NOT NULL DEFAULT 'submitted'
        CHECK (status IN ('submitted', 'in_progress', 'completed',
                          'failed', 'expired', 'cancelled', 'applied')),
    -- Caller context needed to apply results, keyed by custom_id.
    payload_json   TEXT NOT NULL DEFAULT '{}',
    -- Billing attribution per custom_id ({"user_id", "label"}): a batched call's
    -- tokens are only known when results land, so who to charge is recorded now.
    item_meta_json TEXT NOT NULL DEFAULT '{}',
    item_count     INTEGER NOT NULL DEFAULT 0,
    error          TEXT,
    submitted_at   TEXT NOT NULL,
    completed_at   TEXT,                           -- reached a terminal state
    applied_at     TEXT,                           -- results written back
    -- Provider-reported epoch seconds. submitted_at/completed_at above record
    -- when *we* acted, so completed_at carries up to one poll interval of
    -- detection lag; these are the provider's own clock and are what
    -- turnaround_stats measures when available.
    provider_submitted_at INTEGER,
    provider_completed_at INTEGER,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_llm_batch_jobs_open
    ON llm_batch_jobs(status, submitted_at);
CREATE INDEX IF NOT EXISTS idx_llm_batch_jobs_kind
    ON llm_batch_jobs(kind, completed_at);

-- Manager-supplied code-execution images. MIRA builds each from `dockerfile`
-- (the source of truth — the uploaded file is never re-read) and owns the tag,
-- so a manager can never point the runner at an arbitrary registry image.
--
-- `description` + `packages_json` are what the mentor persona is told about the
-- environment; the Dockerfile itself is deliberately not shown to the model
-- (noisy, token-hungry, and pins versions the manager may not have meant to
-- advertise). They are seeded by parsing the Dockerfile at upload time as an
-- editable suggestion, not as ground truth.
--
-- `default_mem_limit_mb` is the image's memory floor. The global 64m default
-- OOMs any scientific-Python image (numpy alone is ~40-60MB RSS, pandas
-- ~90-120MB), so an image that needs more declares it here; a per-exercise
-- `run_mem_limit_mb` still wins when set.
--
-- `image_digest` is what the daemon actually holds. It feeds the sandbox-listing
-- fingerprint: a rebuild leaves the tag unchanged but the content different, so
-- keying cached listings on the tag alone would leave them stale.
CREATE TABLE IF NOT EXISTS runner_images (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    image_uid            TEXT NOT NULL UNIQUE,
    slug                 TEXT NOT NULL UNIQUE,
    title                TEXT NOT NULL,
    description          TEXT NOT NULL DEFAULT '',
    packages_json        TEXT NOT NULL DEFAULT '[]',
    dockerfile           TEXT NOT NULL DEFAULT '',
    tag                  TEXT NOT NULL,
    status               TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'building', 'ready',
                          'build_failed', 'smoke_failed', 'missing')),
    default_mem_limit_mb INTEGER,
    -- Architecture to build for ("linux/amd64"), or NULL to let MIRA infer it.
    -- Explicit because a manager whose toolchain is amd64-only on an arm host
    -- has a real intent MIRA cannot guess, and because the built image's own
    -- architecture is checked against it — a build that quietly produces the
    -- wrong arch yields binaries that fail only in a student's session.
    platform             TEXT,
    -- Commands proving the image's non-Python tools actually run, one per line
    -- of JSON list. The package list is Python-only and import-checked, which
    -- says nothing about a CLI tool: an amd64 binary in an arm64 rootfs is
    -- present and executable and still cannot run.
    tool_checks_json     TEXT NOT NULL DEFAULT '[]',
    is_builtin           INTEGER NOT NULL DEFAULT 0,
    build_log            TEXT NOT NULL DEFAULT '',
    built_at             TEXT,
    image_digest         TEXT,
    size_bytes           INTEGER,
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_runner_images_status
    ON runner_images(status);

-- Files staged into an image's build context. A build gets no host directory —
-- MIRA composes the tar itself — so a Dockerfile that COPYs a manager's own
-- script needs that script attached here first. Bytes live on disk at
-- <runner_image_files_dir>/<image_id>/<filename>; only metadata is stored here,
-- matching exercise_files above.
CREATE TABLE IF NOT EXISTS runner_image_files (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    image_id       INTEGER NOT NULL,
    filename       TEXT NOT NULL,
    size_bytes     INTEGER NOT NULL,
    content_sha256 TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    UNIQUE (image_id, filename),
    FOREIGN KEY (image_id) REFERENCES runner_images(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_runner_image_files_image
    ON runner_image_files(image_id);

-- Small per-user UI flags that must outlive one browser: "has this student met
-- the intro for pair coding?" and anything like it. Deliberately a generic
-- key/value table rather than a column per flag — the alternative, localStorage,
-- re-nags on a lab machine or a second device and cannot be reset centrally.
-- Client-writable, so key/value shape is constrained at the route.
CREATE TABLE IF NOT EXISTS user_ui_state (
    user_id    INTEGER NOT NULL REFERENCES users(id),
    key        TEXT    NOT NULL,
    value      TEXT    NOT NULL,
    updated_at TEXT    NOT NULL,
    PRIMARY KEY (user_id, key)
);

-- Pre-bucketed latency counters (manager responsiveness report).
--
-- One row per (metric, local date, dimension, bin). Chosen over a row per call
-- because a bin incremented in place never grows; the trade is that edges and
-- dimensions are frozen at write time, since the raw values are not kept.
-- `total_ms`/`max_ms` ride along so an exact mean and worst case survive edges
-- that turn out wrong. `date` is a LOCAL date in the usage timezone, matching
-- llm_usage's convention, so a day rolls over at the deployment's midnight.
CREATE TABLE IF NOT EXISTS latency_counters (
    metric    TEXT    NOT NULL,
    date      TEXT    NOT NULL,
    dimension TEXT    NOT NULL DEFAULT '',
    bin_index INTEGER NOT NULL,
    count     INTEGER NOT NULL DEFAULT 0,
    total_ms  INTEGER NOT NULL DEFAULT 0,
    max_ms    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (metric, date, dimension, bin_index)
);

CREATE INDEX IF NOT EXISTS idx_latency_counters_metric_date
    ON latency_counters(metric, date);

-- Things that happened but took no measurable time — a student turned away
-- because the runner queue was full, a run killed by the timeout or the memory
-- cap. Tallies, not distributions, so they carry no bins.
CREATE TABLE IF NOT EXISTS latency_events (
    metric    TEXT    NOT NULL,
    date      TEXT    NOT NULL,
    dimension TEXT    NOT NULL DEFAULT '',
    count     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (metric, date, dimension)
);

-- Append-only record of what a manager changed on a live exercise, and what it
-- did to the sessions running in it.
--
-- Two notes, not one. The manager's most valuable entry is often about
-- something the student must never read — "a student's answer should have
-- counted, so I broadened the rubric" describes an answer key — and with a
-- single student-visible field the pressure is to either leak it or write
-- nothing. `student_note` is rendered to students; `internal_note` never is.
--
-- `topic_uid` scopes an entry to one TA office-hours topic ('' = the whole
-- exercise). An edit to one topic must not badge the others: none of them
-- changed, and TA content is withheld from students until they open it, so an
-- entry about a topic they have not started would both mislead and pre-empt.
--
-- Entries are never edited. A student note that turns out to leak is
-- *redacted* — blanked in place, with `redacted_at` set — so the record that
-- something was said at that moment survives.
--
-- `created_at` is UTC; the manager and student views render it in the course
-- run's own timezone (see `usage/periods.py`), which is what makes "did this
-- change since I last worked on it?" answerable at a glance.
CREATE TABLE IF NOT EXISTS exercise_changelog (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    exercise_id    INTEGER NOT NULL REFERENCES exercises(id) ON DELETE CASCADE,
    topic_uid      TEXT    NOT NULL DEFAULT '',
    created_at     TEXT    NOT NULL,
    author_user_id INTEGER REFERENCES users(id),
    severity       TEXT    NOT NULL,
    sessions_reset INTEGER NOT NULL DEFAULT 0,
    student_note   TEXT    NOT NULL DEFAULT '',
    internal_note  TEXT    NOT NULL DEFAULT '',
    redacted_at    TEXT
);

CREATE INDEX IF NOT EXISTS idx_exercise_changelog_exercise
    ON exercise_changelog(exercise_id, id DESC);
