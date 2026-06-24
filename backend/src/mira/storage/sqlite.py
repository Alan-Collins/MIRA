"""aiosqlite-backed ConversationRepository."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import aiosqlite

from .base import ConversationMeta, ExerciseHistoryEntry, Message, Session

logger = logging.getLogger(__name__)


SCHEMA_PATH = Path(__file__).parent / "schema.sql"


def _parse_legacy_criteria(raw: str) -> list[str]:
    lines = [line.strip() for line in raw.splitlines()]
    parsed = []
    for line in lines:
        if not line:
            continue
        for prefix in ("- ", "* ", "• ", "1.", "2.", "3.", "4.", "5.", "6.", "7.", "8.", "9."):
            if line.startswith(prefix):
                line = line[len(prefix):].strip()
                break
        if line:
            parsed.append(line)
    return parsed


async def migrate_success_criteria_to_rows(conn: aiosqlite.Connection) -> None:
    """Convert legacy success_criteria text into objective_mastery_criteria rows. Idempotent."""
    async with conn.execute(
        "SELECT id, success_criteria FROM course_objectives"
        " WHERE success_criteria IS NOT NULL AND success_criteria != ''"
    ) as cur:
        rows = await cur.fetchall()

    now = _now_iso()
    logged_sample = False
    for objective_id, raw in rows:
        already = (
            await (
                await conn.execute(
                    "SELECT COUNT(*) FROM objective_mastery_criteria WHERE objective_id = ?",
                    (objective_id,),
                )
            ).fetchone()
        )[0]
        if already:
            continue
        labels = _parse_legacy_criteria(raw)
        if not logged_sample:
            logger.info(
                "success_criteria migration sample — original: %r  parsed: %r",
                raw[:200],
                labels[:5],
            )
            logged_sample = True
        for position, label in enumerate(labels):
            await conn.execute(
                "INSERT INTO objective_mastery_criteria"
                " (criterion_uid, objective_id, position, label, description,"
                "  visible_to_persona, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, NULL, 1, ?, ?)",
                (f"crit_{uuid4().hex}", objective_id, position, label, now, now),
            )
    await conn.commit()


async def run_migrations(conn: aiosqlite.Connection) -> None:
    """Migrate older DBs to the current schema. Idempotent.

    schema.sql ships the current shape; this function brings pre-existing
    databases up to that shape using ALTER TABLE for each missing column.
    """
    async with conn.execute("PRAGMA table_info(sessions)") as cur:
        session_cols = {row[1] for row in await cur.fetchall()}
    if session_cols and "topic_uid" not in session_cols:
        await conn.execute("ALTER TABLE sessions ADD COLUMN topic_uid TEXT")
        await conn.commit()
    if session_cols and "last_summarized_message_id" not in session_cols:
        await conn.execute(
            "ALTER TABLE sessions ADD COLUMN last_summarized_message_id"
            " INTEGER NOT NULL DEFAULT 0"
        )
        await conn.commit()
    if session_cols and "testout_objective_id" not in session_cols:
        await conn.execute(
            "ALTER TABLE sessions ADD COLUMN testout_objective_id INTEGER"
        )
        await conn.commit()
    if session_cols and "is_test_run" not in session_cols:
        await conn.execute(
            "ALTER TABLE sessions ADD COLUMN is_test_run INTEGER NOT NULL DEFAULT 0"
        )
        await conn.commit()
    if session_cols and "test_seq" not in session_cols:
        await conn.execute("ALTER TABLE sessions ADD COLUMN test_seq INTEGER")
        await conn.commit()
    if session_cols and "starred" not in session_cols:
        await conn.execute(
            "ALTER TABLE sessions ADD COLUMN starred INTEGER NOT NULL DEFAULT 0"
        )
        await conn.commit()
    if session_cols and "learning_signal" not in session_cols:
        await conn.execute(
            "ALTER TABLE sessions ADD COLUMN learning_signal INTEGER NOT NULL DEFAULT 0"
        )
        await conn.commit()
    if session_cols and "learning_signal_objective_slugs" not in session_cols:
        await conn.execute(
            "ALTER TABLE sessions ADD COLUMN learning_signal_objective_slugs TEXT"
        )
        await conn.commit()

    async with conn.execute("PRAGMA table_info(users)") as cur:
        user_cols = {row[1] for row in await cur.fetchall()}
    if user_cols and "mentor_personality" not in user_cols:
        await conn.execute("ALTER TABLE users ADD COLUMN mentor_personality TEXT")
        await conn.commit()

    async with conn.execute("PRAGMA table_info(messages)") as cur:
        message_cols = {row[1] for row in await cur.fetchall()}
    if message_cols and "content_json" not in message_cols:
        await conn.execute("ALTER TABLE messages ADD COLUMN content_json TEXT")
        await conn.commit()

    async with conn.execute("PRAGMA table_info(exercises)") as cur:
        exercise_cols = {row[1] for row in await cur.fetchall()}
    if exercise_cols and "before_script" not in exercise_cols:
        await conn.execute("ALTER TABLE exercises ADD COLUMN before_script TEXT")
        await conn.commit()
    if exercise_cols and "run_mem_limit_mb" not in exercise_cols:
        await conn.execute("ALTER TABLE exercises ADD COLUMN run_mem_limit_mb INTEGER")
        await conn.commit()
    if exercise_cols and "run_timeout_s" not in exercise_cols:
        await conn.execute("ALTER TABLE exercises ADD COLUMN run_timeout_s INTEGER")
        await conn.commit()
    if exercise_cols and "is_test_draft" not in exercise_cols:
        await conn.execute(
            "ALTER TABLE exercises ADD COLUMN is_test_draft INTEGER NOT NULL DEFAULT 0"
        )
        await conn.commit()
    if exercise_cols and "test_draft_source_id" not in exercise_cols:
        await conn.execute(
            "ALTER TABLE exercises ADD COLUMN test_draft_source_id INTEGER"
        )
        await conn.commit()
    if exercise_cols and "objective_criteria_uids_json" not in exercise_cols:
        await conn.execute(
            "ALTER TABLE exercises ADD COLUMN objective_criteria_uids_json"
            " TEXT NOT NULL DEFAULT '{}'"
        )
        await conn.commit()

    async with conn.execute("PRAGMA table_info(learning_evidence_events)") as cur:
        evidence_cols = {row[1] for row in await cur.fetchall()}
    if evidence_cols and "criterion_id" not in evidence_cols:
        await conn.execute(
            "ALTER TABLE learning_evidence_events ADD COLUMN criterion_id INTEGER"
            " REFERENCES objective_mastery_criteria(id)"
        )
        await conn.commit()
    if evidence_cols and "resolves_event_uid" not in evidence_cols:
        await conn.execute(
            "ALTER TABLE learning_evidence_events ADD COLUMN resolves_event_uid TEXT"
        )
        await conn.commit()

    async with conn.execute("PRAGMA table_info(manager_concerns)") as cur:
        concern_cols = {row[1] for row in await cur.fetchall()}
    if concern_cols and "reviewed_at" not in concern_cols:
        await conn.execute("ALTER TABLE manager_concerns ADD COLUMN reviewed_at TEXT")
        await conn.commit()

    async with conn.execute("PRAGMA table_info(user_exercise_state)") as cur:
        state_cols = {row[1] for row in await cur.fetchall()}
    if state_cols and "display_title" not in state_cols:
        await conn.execute("ALTER TABLE user_exercise_state ADD COLUMN display_title TEXT")
        await conn.commit()
    if state_cols and "manual_status" not in state_cols:
        await conn.execute(
            "ALTER TABLE user_exercise_state ADD COLUMN manual_status TEXT"
            " CHECK (manual_status IS NULL OR manual_status IN"
            " ('not_started', 'in_progress', 'finished'))"
        )
        await conn.commit()

    async with conn.execute("PRAGMA table_info(llm_usage)") as cur:
        cols = {row[1] for row in await cur.fetchall()}
    if "model" not in cols:
        await conn.executescript("""
            BEGIN;
            CREATE TABLE llm_usage_new (
                user_id               INTEGER NOT NULL REFERENCES users(id),
                date                  TEXT NOT NULL,
                model                 TEXT NOT NULL DEFAULT '',
                input_tokens          INTEGER NOT NULL DEFAULT 0,
                output_tokens         INTEGER NOT NULL DEFAULT 0,
                cache_read_tokens     INTEGER NOT NULL DEFAULT 0,
                cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, date, model)
            );
            INSERT INTO llm_usage_new (user_id, date, model, input_tokens, output_tokens)
                SELECT user_id, date, '', input_tokens, output_tokens FROM llm_usage;
            DROP TABLE llm_usage;
            ALTER TABLE llm_usage_new RENAME TO llm_usage;
            COMMIT;
        """)
        cols.add("model")
    if "label" not in cols:
        await conn.executescript("""
            BEGIN;
            CREATE TABLE llm_usage_new (
                user_id               INTEGER NOT NULL REFERENCES users(id),
                date                  TEXT NOT NULL,
                model                 TEXT NOT NULL DEFAULT '',
                label                 TEXT NOT NULL DEFAULT '',
                input_tokens          INTEGER NOT NULL DEFAULT 0,
                output_tokens         INTEGER NOT NULL DEFAULT 0,
                cache_read_tokens     INTEGER NOT NULL DEFAULT 0,
                cache_creation_tokens INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, date, model, label)
            );
            INSERT INTO llm_usage_new
                (user_id, date, model, label, input_tokens, output_tokens,
                 cache_read_tokens, cache_creation_tokens)
                SELECT user_id, date, model, '', input_tokens, output_tokens,
                       cache_read_tokens, cache_creation_tokens
                FROM llm_usage;
            DROP TABLE llm_usage;
            ALTER TABLE llm_usage_new RENAME TO llm_usage;
            COMMIT;
        """)
    # Table creation lives in schema.sql alone (executed before this function
    # on every connect, with CREATE TABLE IF NOT EXISTS); this function only
    # reshapes pre-existing tables.
    await conn.commit()

    await migrate_user_ids_to_int(conn)


# A1: tables whose user_id-style columns moved from the username TEXT scheme to
# users.id INTEGER + FK. (llm_usage was already INTEGER; messages keys via conv_id.)
_USER_ID_TABLES: list[tuple[str, tuple[str, ...]]] = [
    ("sessions", ("user_id",)),
    ("exercises", ("created_by_user_id", "target_user_id")),
    ("pipeline_audit_logs", ("user_id",)),
    ("learning_evidence_events", ("user_id",)),
    ("student_objective_states", ("user_id",)),
    ("hidden_test_runs", ("user_id",)),
    ("session_summaries", ("user_id",)),
    ("manager_session_insights", ("user_id",)),
    ("manager_concern_flags", ("user_id",)),
    ("manager_concerns", ("user_id",)),
    ("manager_student_profiles", ("user_id",)),
    ("user_exercise_state", ("user_id",)),
    ("issue_reports", ("user_id",)),
    ("user_shared_exercises", ("user_id",)),
]

# (table, column) pairs declared NOT NULL: an unresolvable user_id cannot be
# nulled, so the row is dropped (skip + warn). Every other pair is nullable, so
# an unresolvable value becomes NULL and the row is kept.
_NOT_NULL_USER_ID_COLS: set[tuple[str, str]] = {
    ("learning_evidence_events", "user_id"),
    ("student_objective_states", "user_id"),
    ("session_summaries", "user_id"),
    ("manager_session_insights", "user_id"),
    ("manager_concern_flags", "user_id"),
    ("manager_concerns", "user_id"),
    ("manager_student_profiles", "user_id"),
    ("user_exercise_state", "user_id"),
    ("issue_reports", "user_id"),
    ("user_shared_exercises", "user_id"),
}

# Child tables (no user_id of their own) that FK-reference a table whose orphan
# rows may be dropped above; any now-dangling children are deleted before the
# integrity check so a dropped parent can't fail PRAGMA foreign_key_check.
_DANGLING_CLEANUP: list[tuple[str, str, str, str]] = [
    # (child_table, child_fk_col, parent_table, parent_pk_col)
    ("manager_concern_events", "concern_id", "manager_concerns", "id"),
]


async def _column_type(conn: aiosqlite.Connection, table: str, col: str) -> str | None:
    async with conn.execute(f"PRAGMA table_info({table})") as cur:
        for row in await cur.fetchall():
            if row[1] == col:
                return row[2]
    return None


async def _column_names(conn: aiosqlite.Connection, table: str) -> list[str]:
    async with conn.execute(f"PRAGMA table_info({table})") as cur:
        return [row[1] for row in await cur.fetchall()]


async def _table_exists(conn: aiosqlite.Connection, table: str) -> bool:
    async with conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ) as cur:
        return await cur.fetchone() is not None


async def migrate_user_ids_to_int(conn: aiosqlite.Connection) -> None:
    """Rewire username-keyed user_id columns to users.id INTEGER + FK. Idempotent.

    Pre-A1 databases keyed sessions, evidence, analytics, etc. by the username
    string (and, for some session rows, the numeric id as text); the current
    schema keys them by users.id with real foreign keys. This rebuilds each
    affected table to the schema.sql shape and resolves each value to a users.id.
    Rows whose user_id cannot be resolved are dropped (NOT NULL columns) or
    nulled (nullable columns), with a warning — acceptable pre-release.

    Mechanics follow SQLite's supported procedure for non-trivial schema changes:
    foreign_keys OFF, legacy_alter_table ON (so renaming a referenced table does
    not rewrite other tables' FK clauses), rename each table aside, recreate the
    new shape from schema.sql (the sole DDL source), copy data with resolution,
    then PRAGMA foreign_key_check before committing.
    """
    # Applicability + idempotency gate: a declared-TEXT sessions.user_id marks a
    # pre-A1 DB. Absent (fresh/partial) or already INTEGER => nothing to do.
    declared = await _column_type(conn, "sessions", "user_id")
    if declared is None or declared.upper() != "TEXT":
        return

    async with conn.execute("SELECT id, username FROM users") as cur:
        user_rows = await cur.fetchall()
    valid_ids: set[int] = {uid for uid, _ in user_rows}
    # numeric-id-as-text first, then username (username wins on collision).
    resolve: dict[str, int] = {str(uid): uid for uid, _ in user_rows}
    for uid, username in user_rows:
        if username is not None:
            resolve[str(username)] = uid

    def resolve_value(raw: object) -> tuple[int | None, bool]:
        if raw is None:
            return None, True
        if isinstance(raw, int):
            return (raw, True) if raw in valid_ids else (None, False)
        key = str(raw)
        if key in resolve:
            return resolve[key], True
        return None, False

    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")

    await conn.commit()
    await conn.execute("PRAGMA foreign_keys=OFF")
    await conn.execute("PRAGMA legacy_alter_table=ON")
    try:
        present: list[tuple[str, tuple[str, ...]]] = []
        for table, cols in _USER_ID_TABLES:
            if not await _table_exists(conn, table):
                continue
            present.append((table, cols))
            # Capture and drop explicitly-named indexes (sql IS NOT NULL skips the
            # auto-indexes backing UNIQUE/PK) so schema.sql can recreate them.
            async with conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
                " AND tbl_name=? AND sql IS NOT NULL",
                (table,),
            ) as icur:
                idx_names = [r[0] for r in await icur.fetchall()]
            await conn.execute(f"ALTER TABLE {table} RENAME TO _mig_{table}")
            for idx in idx_names:
                await conn.execute(f"DROP INDEX IF EXISTS {idx}")

        # Recreate the renamed tables (new shape) and their indexes; every other
        # table already exists, so its CREATE ... IF NOT EXISTS is a no-op.
        await conn.executescript(schema_sql)

        for table, user_cols in present:
            old_cols = await _column_names(conn, f"_mig_{table}")
            new_cols = set(await _column_names(conn, table))
            shared = [c for c in old_cols if c in new_cols]
            collist = ", ".join(shared)
            placeholders = ", ".join("?" for _ in shared)
            user_idx = {c: shared.index(c) for c in user_cols if c in shared}
            async with conn.execute(f"SELECT {collist} FROM _mig_{table}") as rcur:
                rows = await rcur.fetchall()
            dropped = 0
            for row in rows:
                values = list(row)
                drop_row = False
                for col, i in user_idx.items():
                    resolved, ok = resolve_value(values[i])
                    if not ok and (table, col) in _NOT_NULL_USER_ID_COLS:
                        drop_row = True
                        break
                    values[i] = resolved
                if drop_row:
                    dropped += 1
                    continue
                await conn.execute(
                    f"INSERT INTO {table} ({collist}) VALUES ({placeholders})", values
                )
            if dropped:
                logger.warning(
                    "user-id migration: dropped %d %s row(s) with unresolvable user_id",
                    dropped,
                    table,
                )
            await conn.execute(f"DROP TABLE _mig_{table}")

        # Remove children orphaned by any dropped parent rows above.
        for child, fk_col, parent, pk_col in _DANGLING_CLEANUP:
            if await _table_exists(conn, child) and await _table_exists(conn, parent):
                await conn.execute(
                    f"DELETE FROM {child} WHERE {fk_col} IS NOT NULL"
                    f" AND {fk_col} NOT IN (SELECT {pk_col} FROM {parent})"
                )

        async with conn.execute("PRAGMA foreign_key_check") as fcur:
            violations = await fcur.fetchall()
        if violations:
            await conn.rollback()
            raise RuntimeError(
                f"user-id migration left foreign-key violations: {violations[:5]}"
            )
        await conn.commit()
    finally:
        await conn.execute("PRAGMA foreign_keys=ON")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SqliteRepository:
    """Conversation storage on aiosqlite.

    One connection is opened in ``connect`` and closed in ``close``. Callers
    are expected to own the lifecycle (the FastAPI lifespan in practice).
    """

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)
        self._db: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._db = await aiosqlite.connect(self._db_path)
        await self._db.execute("PRAGMA foreign_keys = ON")
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        await self._db.executescript(schema)
        await self._db.commit()
        await self._apply_migrations()

    async def _apply_migrations(self) -> None:
        await run_migrations(self._db)
        await self._reset_stale_pipeline_statuses()
        await self._seed_system_config()
        await migrate_success_criteria_to_rows(self._db)

    async def _reset_stale_pipeline_statuses(self) -> None:
        """Reset any pipeline_status='running' left over from a previous server crash."""
        await self._db.execute(
            "UPDATE sessions SET pipeline_status = 'failed' WHERE pipeline_status = 'running'"
        )
        await self._db.commit()

    async def _seed_system_config(self) -> None:
        from .config_repository import CONFIG_DEFAULTS
        for key, value in CONFIG_DEFAULTS.items():
            await self._db.execute(
                "INSERT OR IGNORE INTO system_config (key, value, updated_at) VALUES (?, ?, ?)",
                (key, value, _now_iso()),
            )
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    @property
    def _conn(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("SqliteRepository.connect() was not called")
        return self._db

    async def ensure_session(
        self,
        conv_id: str,
        kind: str,
        parent_conv_id: str | None = None,
        user_id: str | None = None,
        topic_uid: str | None = None,
    ) -> Session:
        existing = await self.get_session(conv_id)
        if existing is not None:
            return existing
        created_at = _now_iso()
        # OR IGNORE: two near-simultaneous joins (double-clicked tab, reconnect
        # race) must not raise IntegrityError on the conv_id primary key.
        await self._conn.execute(
            "INSERT OR IGNORE INTO sessions (conv_id, kind, parent_conv_id, user_id, topic_uid, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (conv_id, kind, parent_conv_id, user_id, topic_uid, created_at),
        )
        await self._conn.commit()
        session = await self.get_session(conv_id)
        assert session is not None  # row exists: just inserted or won the race
        return session

    async def create_test_session(
        self,
        conv_id: str,
        *,
        kind: str,
        user_id: str | None,
        exercise_id: int,
        topic_uid: str | None = None,
    ) -> Session:
        """Pre-create a manager "test exercise" session row.

        Assigns ``test_seq = max(test_seq)+1`` over this exercise's existing test
        sessions (1 when none), so numbering never collides; a gap after deleting
        the highest session is acceptable. The conversation title is set to
        ``test_session_N`` for display. ``ensure_session`` is idempotent, so a
        later WebSocket join finds this row and leaves its test flags intact.
        """
        async with self._conn.execute(
            "SELECT COALESCE(MAX(test_seq), 0) FROM sessions"
            " WHERE exercise_id = ? AND is_test_run = 1",
            (exercise_id,),
        ) as cur:
            row = await cur.fetchone()
        next_seq = (row[0] or 0) + 1
        await self._conn.execute(
            "INSERT INTO sessions"
            " (conv_id, kind, user_id, created_at, exercise_id, topic_uid,"
            "  conversation_title, is_test_run, test_seq)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (
                conv_id, kind, user_id, _now_iso(), exercise_id, topic_uid,
                f"test_session_{next_seq}", next_seq,
            ),
        )
        await self._conn.commit()
        session = await self.get_session(conv_id)
        assert session is not None
        return session

    async def list_test_sessions(self, exercise_ids: list[int]) -> list[Session]:
        """List manager test sessions across the given exercise ids (the real
        exercise plus any test-draft clone), ordered by test_seq."""
        if not exercise_ids:
            return []
        placeholders = ", ".join("?" for _ in exercise_ids)
        async with self._conn.execute(
            "SELECT conv_id, kind, parent_conv_id, user_id, created_at,"
            " exercise_id, topic_uid, archived, archive_reason, testout_objective_id,"
            " is_test_run, test_seq"
            f" FROM sessions WHERE is_test_run = 1 AND exercise_id IN ({placeholders})"
            " ORDER BY test_seq, created_at",
            tuple(exercise_ids),
        ) as cur:
            rows = await cur.fetchall()
        return [
            Session(
                conv_id=r[0], kind=r[1], parent_conv_id=r[2], user_id=r[3],
                created_at=r[4], exercise_id=r[5], topic_uid=r[6],
                archived=bool(r[7]), archive_reason=r[8], testout_objective_id=r[9],
                is_test_run=bool(r[10]), test_seq=r[11],
            )
            for r in rows
        ]

    async def delete_session_hard(self, conv_id: str) -> None:
        """Permanently delete a session and its messages (used for test sessions)."""
        await self._conn.execute("DELETE FROM messages WHERE conv_id = ?", (conv_id,))
        await self._conn.execute("DELETE FROM sessions WHERE conv_id = ?", (conv_id,))
        await self._conn.commit()

    async def get_session_owner(self, conv_id: str) -> str | None:
        async with self._conn.execute(
            "SELECT user_id FROM sessions WHERE conv_id = ?", (conv_id,)
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return row[0]  # may be None if user_id was not set

    async def get_session(self, conv_id: str) -> Session | None:
        async with self._conn.execute(
            "SELECT conv_id, kind, parent_conv_id, user_id, created_at,"
            " exercise_id, topic_uid, archived, archive_reason, testout_objective_id,"
            " is_test_run, test_seq, learning_signal, learning_signal_objective_slugs"
            " FROM sessions WHERE conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return Session(
            conv_id=row[0], kind=row[1], parent_conv_id=row[2], user_id=row[3],
            created_at=row[4], exercise_id=row[5], topic_uid=row[6],
            archived=bool(row[7]), archive_reason=row[8], testout_objective_id=row[9],
            is_test_run=bool(row[10]), test_seq=row[11],
            learning_signal=bool(row[12]),
            learning_signal_objective_slugs=json.loads(row[13]) if row[13] else None,
        )

    async def set_session_exercise(self, conv_id: str, exercise_id: int) -> None:
        await self._conn.execute(
            "UPDATE sessions SET exercise_id = ? WHERE conv_id = ?",
            (exercise_id, conv_id),
        )
        await self._conn.commit()

    async def set_session_testout_objective(
        self, conv_id: str, objective_id: int | None
    ) -> None:
        """Record (or clear) the objective a test-out session is assessing."""
        await self._conn.execute(
            "UPDATE sessions SET testout_objective_id = ? WHERE conv_id = ?",
            (objective_id, conv_id),
        )
        await self._conn.commit()

    async def set_session_topic(self, conv_id: str, topic_uid: str | None) -> None:
        await self._conn.execute(
            "UPDATE sessions SET topic_uid = ? WHERE conv_id = ?",
            (topic_uid, conv_id),
        )
        await self._conn.commit()

    async def archive_session(self, conv_id: str, reason: str) -> None:
        await self._conn.execute(
            "UPDATE sessions SET archived = 1, archive_reason = ? WHERE conv_id = ?",
            (reason, conv_id),
        )
        await self._conn.commit()

    async def has_any_mentor_messages(self, user_id: str) -> bool:
        """Return True if this user has any non-hidden messages in any mentor_standalone session."""
        async with self._conn.execute(
            "SELECT 1 FROM messages m"
            " JOIN sessions s ON m.conv_id = s.conv_id"
            " WHERE s.user_id = ? AND s.kind = 'mentor_standalone' AND m.hidden = 0"
            " LIMIT 1",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        return row is not None

    async def get_active_sessions_for_exercise(self, exercise_id: int) -> list[Session]:
        async with self._conn.execute(
            "SELECT conv_id, kind, parent_conv_id, user_id, created_at,"
            " exercise_id, topic_uid, archived, archive_reason"
            " FROM sessions WHERE exercise_id = ? AND archived = 0"
            " AND (is_test_run = 0 OR is_test_run IS NULL)",
            (exercise_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [
            Session(
                conv_id=r[0], kind=r[1], parent_conv_id=r[2], user_id=r[3],
                created_at=r[4], exercise_id=r[5], topic_uid=r[6],
                archived=bool(r[7]), archive_reason=r[8],
            )
            for r in rows
        ]

    async def list_sessions_for_exercise_user(
        self, user_id: str, exercise_id: int
    ) -> list[Session]:
        async with self._conn.execute(
            "SELECT conv_id, kind, parent_conv_id, user_id, created_at,"
            " exercise_id, topic_uid, archived, archive_reason"
            " FROM sessions"
            " WHERE user_id = ? AND exercise_id = ?"
            " AND (is_test_run = 0 OR is_test_run IS NULL)"
            " ORDER BY created_at, conv_id",
            (user_id, exercise_id),
        ) as cur:
            rows = await cur.fetchall()
        return [
            Session(
                conv_id=r[0], kind=r[1], parent_conv_id=r[2], user_id=r[3],
                created_at=r[4], exercise_id=r[5], topic_uid=r[6],
                archived=bool(r[7]), archive_reason=r[8],
            )
            for r in rows
        ]

    async def list_messages(self, conv_id: str) -> list[Message]:
        async with self._conn.execute(
            "SELECT id, role, content, ts, hidden, content_json"
            " FROM messages WHERE conv_id = ? ORDER BY id",
            (conv_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [
            Message(
                id=r[0], role=r[1], content=r[2], ts=r[3],
                hidden=bool(r[4]), content_json=r[5],
            )
            for r in rows
        ]

    async def append_message(
        self,
        conv_id: str,
        role: str,
        content: str,
        hidden: bool = False,
        content_json: str | None = None,
    ) -> Message:
        ts = _now_iso()
        cur = await self._conn.execute(
            "INSERT INTO messages (conv_id, role, content, ts, hidden, content_json)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (conv_id, role, content, ts, int(hidden), content_json),
        )
        await self._conn.commit()
        return Message(
            id=cur.lastrowid or 0, role=role, content=content, ts=ts,
            hidden=hidden, content_json=content_json,
        )

    async def append_message_if_absent(
        self, conv_id: str, role: str, content: str, hidden: bool = False
    ) -> Message | None:
        """Append only when the conversation has no messages yet.

        Atomic at the SQL level so two concurrent auto-greeting fires (two tabs
        joining a fresh conversation) cannot both seed a greeting. Returns the
        inserted message, or None when the conversation already has messages.
        """
        ts = _now_iso()
        cur = await self._conn.execute(
            "INSERT INTO messages (conv_id, role, content, ts, hidden)"
            " SELECT ?, ?, ?, ?, ?"
            " WHERE NOT EXISTS (SELECT 1 FROM messages WHERE conv_id = ?)",
            (conv_id, role, content, ts, int(hidden), conv_id),
        )
        await self._conn.commit()
        if cur.rowcount == 0:
            return None
        return Message(id=cur.lastrowid or 0, role=role, content=content, ts=ts, hidden=hidden)

    async def clear_messages(self, conv_id: str) -> None:
        await self._conn.execute("DELETE FROM messages WHERE conv_id = ?", (conv_id,))
        await self._conn.commit()

    async def delete_message(self, message_id: int) -> None:
        await self._conn.execute("DELETE FROM messages WHERE id = ?", (message_id,))
        await self._conn.commit()

    async def save_code_snapshot(self, conv_id: str, language: str, content: str) -> None:
        await self._conn.execute(
            "UPDATE sessions SET code_snapshot_language = ?, code_snapshot_content = ? WHERE conv_id = ?",
            (language, content, conv_id),
        )
        await self._conn.commit()

    async def get_code_snapshot(self, conv_id: str) -> tuple[str, str] | None:
        async with self._conn.execute(
            "SELECT code_snapshot_language, code_snapshot_content FROM sessions WHERE conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None or row[0] is None:
            return None
        return (row[0], row[1])

    async def list_conversations(self, kind: str, user_id: str) -> list[ConversationMeta]:
        async with self._conn.execute(
            """
            SELECT s.conv_id, s.conversation_title, s.created_at,
                   MAX(m.ts) AS last_message_at
            FROM sessions s
            LEFT JOIN messages m ON m.conv_id = s.conv_id
            WHERE s.kind = ? AND s.user_id = ? AND (s.archived = 0 OR s.archived IS NULL)
            GROUP BY s.conv_id
            ORDER BY last_message_at DESC NULLS LAST, s.created_at DESC
            """,
            (kind, user_id),
        ) as cur:
            rows = await cur.fetchall()
        return [
            ConversationMeta(
                conv_id=r[0],
                title=r[1],
                created_at=r[2],
                last_message_at=r[3],
            )
            for r in rows
        ]

    async def list_exercise_history(self, user_id: str) -> list[ExerciseHistoryEntry]:
        """Pipeline-processed sessions for a user, newest first.

        "Processed" means the summariser has advanced the watermark at least
        once (``last_summarized_message_id > 0``), which only happens on the
        success path right before ``pipeline_status`` becomes ``'complete'``
        (see chat_service). We deliberately do *not* filter on
        ``pipeline_status`` itself: a later re-run of an already-summarised
        session can be ``'running'``/``'failed'`` while still having valid prior
        evidence, and a freshly-completed session has status ``'complete'``
        (not ``NULL``). Includes archived (e.g. discarded restart) sessions so a
        student can still find them; excludes manager test runs and mentor popups.
        """
        async with self._conn.execute(
            """
            SELECT s.conv_id, s.kind, s.conversation_title, s.exercise_id,
                   e.title AS exercise_title, s.created_at,
                   MAX(m.ts) AS last_message_at, s.starred, s.archived
            FROM sessions s
            LEFT JOIN messages m ON m.conv_id = s.conv_id
            LEFT JOIN exercises e ON e.id = s.exercise_id
            WHERE s.user_id = ?
              AND (s.is_test_run = 0 OR s.is_test_run IS NULL)
              AND s.last_summarized_message_id > 0
              AND s.kind != 'mentor'
            GROUP BY s.conv_id
            ORDER BY s.created_at DESC
            """,
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [
            ExerciseHistoryEntry(
                conv_id=r[0],
                kind=r[1],
                title=r[2] or r[4],
                exercise_id=r[3],
                exercise_title=r[4],
                created_at=r[5],
                last_message_at=r[6],
                starred=bool(r[7]),
                archived=bool(r[8]),
            )
            for r in rows
        ]

    async def set_session_starred(self, conv_id: str, user_id: str, starred: bool) -> bool:
        """Set/clear a session's star. False if missing, PermissionError if not owner."""
        session = await self.get_session(conv_id)
        if session is None:
            return False
        if session.user_id != user_id:
            raise PermissionError(f"user {user_id!r} does not own conversation {conv_id!r}")
        await self._conn.execute(
            "UPDATE sessions SET starred = ? WHERE conv_id = ?",
            (1 if starred else 0, conv_id),
        )
        await self._conn.commit()
        return True

    async def get_exercise_counts(self, user_id: str) -> dict[str, int]:
        async with self._conn.execute(
            """
            SELECT kind, COUNT(*) AS total
            FROM exercises
            WHERE status = 'available' AND (target_user_id IS NULL OR target_user_id = ?)
            GROUP BY kind
            """,
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        return {row[0]: row[1] for row in rows}

    async def set_conversation_title(self, conv_id: str, title: str) -> None:
        await self._conn.execute(
            "UPDATE sessions SET conversation_title = ? WHERE conv_id = ?",
            (title, conv_id),
        )
        await self._conn.commit()

    async def update_conversation_title(self, conv_id: str, title: str, user_id: str) -> bool:
        session = await self.get_session(conv_id)
        if session is None:
            return False
        if session.user_id != user_id:
            raise PermissionError(f"user {user_id!r} does not own conversation {conv_id!r}")
        await self.set_conversation_title(conv_id, title)
        return True

    async def count_visible_messages_for_user_exercise(
        self, user_id: int, exercise_id: int
    ) -> int:
        """Count non-hidden messages across this user's sessions for an exercise."""
        async with self._conn.execute(
            "SELECT COUNT(*) FROM messages m"
            " JOIN sessions s ON m.conv_id = s.conv_id"
            " WHERE s.user_id = ? AND s.exercise_id = ? AND m.hidden = 0",
            (user_id, exercise_id),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row else 0

    async def get_code_snapshot_for_exercise(
        self, user_id: str, exercise_id: int
    ) -> tuple[str, str] | None:
        """Return (language, code) from the most recent pair_coder session for this user+exercise."""
        async with self._conn.execute(
            "SELECT code_snapshot_language, code_snapshot_content"
            " FROM sessions"
            " WHERE user_id = ? AND exercise_id = ? AND kind = 'pair_coder'"
            "   AND code_snapshot_content IS NOT NULL"
            " ORDER BY created_at DESC LIMIT 1",
            (user_id, exercise_id),
        ) as cur:
            row = await cur.fetchone()
        if row is None or row[0] is None:
            return None
        return (row[0], row[1])

    async def set_learning_signal(
        self, conv_id: str, objective_slugs: list[str] | None = None
    ) -> None:
        """Flag a mentor session as carrying learning signal (monotonic).

        Sets ``learning_signal`` to 1 and unions any newly-named objective slugs
        into the existing set (first-seen order preserved). The flag is never
        cleared and slugs are never dropped: the mentor may recognise the signal
        mid-session, so the whole transcript stays in scope for summarization.
        """
        session = await self.get_session(conv_id)
        if session is None:
            return
        merged = list(session.learning_signal_objective_slugs or [])
        for slug in objective_slugs or []:
            if slug not in merged:
                merged.append(slug)
        await self._conn.execute(
            "UPDATE sessions SET learning_signal = 1,"
            " learning_signal_objective_slugs = ? WHERE conv_id = ?",
            (json.dumps(merged) if merged else None, conv_id),
        )
        await self._conn.commit()

    async def set_pipeline_status(self, conv_id: str, status: str) -> None:
        await self._conn.execute(
            "UPDATE sessions SET pipeline_status = ? WHERE conv_id = ?",
            (status, conv_id),
        )
        await self._conn.commit()

    async def get_last_summarized_message_id(self, conv_id: str) -> int:
        async with self._conn.execute(
            "SELECT last_summarized_message_id FROM sessions WHERE conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else 0

    async def set_last_summarized_message_id(self, conv_id: str, message_id: int) -> None:
        await self._conn.execute(
            "UPDATE sessions SET last_summarized_message_id = ? WHERE conv_id = ?",
            (message_id, conv_id),
        )
        await self._conn.commit()

    async def list_sessions_with_unsummarised_messages(
        self, limit: int = 50
    ) -> list[tuple[str, str | None]]:
        """Return (conv_id, user_id) for non-archived sessions whose newest
        message id exceeds last_summarized_message_id.

        Ordered by largest backlog first so the sweep tackles the most stale
        sessions before hitting its limit. Sessions with no messages are
        excluded (the INNER JOIN drops them).
        """
        async with self._conn.execute(
            """
            SELECT s.conv_id, s.user_id
            FROM sessions s
            JOIN (
                SELECT conv_id, MAX(id) AS max_id
                FROM messages
                GROUP BY conv_id
            ) m ON m.conv_id = s.conv_id
            WHERE m.max_id > s.last_summarized_message_id
              AND (s.archived = 0 OR s.archived IS NULL)
              AND (s.is_test_run = 0 OR s.is_test_run IS NULL)
            ORDER BY (m.max_id - s.last_summarized_message_id) DESC
            LIMIT ?
            """,
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
        return [(r[0], r[1]) for r in rows]

    async def get_user_running_pipeline(self, user_id: str) -> bool:
        """Return True if any session for this user currently has pipeline_status='running'."""
        async with self._conn.execute(
            "SELECT 1 FROM sessions WHERE user_id = ? AND pipeline_status = 'running' LIMIT 1",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        return row is not None

    async def archive_conversation(self, conv_id: str, user_id: str) -> bool:
        """Soft-archive a conversation. Returns False if not found, raises PermissionError if wrong owner."""
        session = await self.get_session(conv_id)
        if session is None:
            return False
        if session.user_id != user_id:
            raise PermissionError(f"user {user_id!r} does not own conversation {conv_id!r}")
        await self._conn.execute(
            "UPDATE sessions SET archived = 1, archive_reason = 'user_deleted' WHERE conv_id = ?",
            (conv_id,),
        )
        await self._conn.commit()
        return True
