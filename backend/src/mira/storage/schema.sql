CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT UNIQUE NOT NULL,
    hashed_password TEXT NOT NULL,
    role            TEXT NOT NULL CHECK (role IN ('user', 'manager')),
    preferred_name  TEXT,
    token_version   INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    conv_id             TEXT PRIMARY KEY,
    kind                TEXT NOT NULL,
    parent_conv_id      TEXT,
    user_id             TEXT,
    created_at          TEXT NOT NULL,
    conversation_title  TEXT,
    pipeline_status     TEXT,
    FOREIGN KEY (parent_conv_id) REFERENCES sessions(conv_id)
);

CREATE TABLE IF NOT EXISTS exercises (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    kind           TEXT NOT NULL,
    title          TEXT NOT NULL,
    description    TEXT,
    manager_prompt TEXT,
    topics         TEXT,
    is_active      INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id  TEXT NOT NULL,
    role     TEXT NOT NULL,
    content  TEXT NOT NULL,
    ts       TEXT NOT NULL,
    FOREIGN KEY (conv_id) REFERENCES sessions(conv_id)
);

CREATE INDEX IF NOT EXISTS idx_messages_conv_id ON messages(conv_id);
CREATE INDEX IF NOT EXISTS idx_sessions_parent  ON sessions(parent_conv_id);

CREATE TABLE IF NOT EXISTS system_config (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS learning_profiles (
    user_id      TEXT NOT NULL,
    persona_name TEXT NOT NULL,
    profile_text TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    PRIMARY KEY (user_id, persona_name)
);

CREATE TABLE IF NOT EXISTS session_summaries (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id      TEXT NOT NULL,
    user_id      TEXT NOT NULL,
    persona_name TEXT NOT NULL,
    session_id   TEXT NOT NULL,
    summary_text TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    FOREIGN KEY (conv_id) REFERENCES sessions(conv_id)
);

CREATE INDEX IF NOT EXISTS idx_session_summaries_user_persona
    ON session_summaries(user_id, persona_name);

CREATE TABLE IF NOT EXISTS manager_session_insights (
    conv_id             TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL,
    session_kind        TEXT NOT NULL,
    exercise_id         INTEGER,
    summary_text        TEXT NOT NULL,
    exercise_outcome    TEXT NOT NULL,
    effectiveness       TEXT NOT NULL,
    difficulty_topics   TEXT NOT NULL,
    concerns            TEXT NOT NULL,
    engagement_signals  TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    FOREIGN KEY (conv_id) REFERENCES sessions(conv_id)
);

CREATE INDEX IF NOT EXISTS idx_manager_session_insights_user_id
    ON manager_session_insights(user_id);
CREATE INDEX IF NOT EXISTS idx_manager_session_insights_exercise_id
    ON manager_session_insights(exercise_id);

CREATE TABLE IF NOT EXISTS manager_concern_flags (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id           TEXT NOT NULL,
    conv_id           TEXT NOT NULL,
    exercise_id       INTEGER,
    category          TEXT NOT NULL,
    severity          TEXT NOT NULL,
    description       TEXT NOT NULL,
    evidence_excerpt  TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    FOREIGN KEY (conv_id) REFERENCES sessions(conv_id)
);

CREATE INDEX IF NOT EXISTS idx_manager_concern_flags_conv_id
    ON manager_concern_flags(conv_id);
CREATE INDEX IF NOT EXISTS idx_manager_concern_flags_user_id
    ON manager_concern_flags(user_id);
CREATE INDEX IF NOT EXISTS idx_manager_concern_flags_exercise_id
    ON manager_concern_flags(exercise_id);

CREATE TABLE IF NOT EXISTS llm_usage (
    user_id               INTEGER NOT NULL REFERENCES users(id),
    date                  TEXT NOT NULL,
    model                 TEXT NOT NULL DEFAULT '',
    input_tokens          INTEGER NOT NULL DEFAULT 0,
    output_tokens         INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens     INTEGER NOT NULL DEFAULT 0,
    cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, date, model)
);
