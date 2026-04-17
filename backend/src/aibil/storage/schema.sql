CREATE TABLE IF NOT EXISTS sessions (
    conv_id        TEXT PRIMARY KEY,
    kind           TEXT NOT NULL,
    parent_conv_id TEXT,
    created_at     TEXT NOT NULL,
    FOREIGN KEY (parent_conv_id) REFERENCES sessions(conv_id)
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
