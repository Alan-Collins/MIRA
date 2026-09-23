"""aiosqlite-backed ConversationRepository."""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from .base import (
    POPUP_MARKER_ROLE,
    ConversationMeta,
    ExerciseHistoryEntry,
    ExerciseHistoryMatch,
    ExerciseHistoryPage,
    Message,
    ParkedPipelineFailure,
    PipelineFailure,
    Session,
)


logger = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).parent / "schema.sql"


def _escape_like(text: str) -> str:
    """Escape LIKE's wildcards so a search term matches itself literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# Columns added to `schema.sql` after the table they belong to already shipped.
#
# `schema.sql` is applied with `CREATE TABLE IF NOT EXISTS`, so a table an
# earlier release created is never revisited and a column added to the file
# afterwards exists only on databases built from scratch. The gap is silent —
# the deployment starts cleanly and then raises `no such column` the first time
# the new code reads the row, which for a state table means every write of a
# student's mastery fails.
#
# Adding a column to `schema.sql` therefore means adding it here too. Each
# declaration must carry a default (or be nullable): that is what lets one
# `ADD COLUMN` backfill existing rows instead of needing a table rebuild.
_EVOLVED_COLUMNS: dict[str, dict[str, str]] = {
    "course_modules": {
        "language": "TEXT",
        "runner_image_id": "INTEGER REFERENCES runner_images(id)",
    },
    "exercises": {
        "completion_criterion_uids_json": "TEXT NOT NULL DEFAULT '[]'",
        "prediction_items_json": "TEXT NOT NULL DEFAULT '[]'",
    },
    "objective_extraction_candidates": {"seed_origin_json": "TEXT"},
    "pipeline_audit_logs": {"unresolved_ids_json": "TEXT"},
    "objective_mastery_criteria": {"verb": "TEXT NOT NULL DEFAULT 'literal'"},
    "sessions": {"sweep_settled_message_id": "INTEGER NOT NULL DEFAULT 0"},
    "student_criterion_states": {
        "pending_unassisted": "INTEGER NOT NULL DEFAULT 0",
    },
    "student_objective_states": {
        "pending_unassisted": "INTEGER NOT NULL DEFAULT 0",
    },
    "user_exercise_state": {
        "review_flag_cleared_event_id": "INTEGER NOT NULL DEFAULT 0",
    },
}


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
        await self._post_connect_setup()

    async def _post_connect_setup(self) -> None:
        await self._add_llm_usage_batch_column()
        await self._widen_learning_note_kinds()
        await self._add_missing_batch_job_columns()
        await self._add_missing_runner_image_columns()
        await self._add_missing_runner_image_build_columns()
        await self._add_missing_exercise_authoring_columns()
        await self._add_missing_session_pipeline_columns()
        await self._add_missing_evolved_columns()
        await self._add_missing_assignment_columns()
        await self._create_exercise_slug_index()
        await self._create_session_search_indexes()
        await self._reset_stale_pipeline_statuses()
        await self._backfill_exercise_uids()
        await self._seed_system_config()
        await self._seed_builtin_runner_image()

    async def _backfill_exercise_uids(self) -> None:
        """Mint a stable uid for legacy exercises created before uids were assigned.

        Module review keys suppressions/fixes/audit on ``exercise_uid``; a NULL one
        breaks (and formerly crashed) the pipeline. New rows get a uid at insert time;
        this covers rows already in an existing DB.
        """
        from .exercise_repository import new_exercise_uid

        async with self._db.execute(
            "SELECT id FROM exercises WHERE exercise_uid IS NULL"
        ) as cur:
            rows = await cur.fetchall()
        for (row_id,) in rows:
            await self._db.execute(
                "UPDATE exercises SET exercise_uid = ? WHERE id = ?",
                (new_exercise_uid(), row_id),
            )
        if rows:
            await self._db.commit()

    async def _add_llm_usage_batch_column(self) -> None:
        """Rebuild ``llm_usage`` with ``batch`` in its primary key.

        Unlike every other migration here this cannot be an ``ADD COLUMN``:
        ``batch`` has to be part of the key, or a batched call and a live one
        sharing a (user, date, model, label) would upsert into the same row and
        be priced at a single rate. SQLite cannot alter a primary key, so the
        table is rebuilt and copied — existing rows predate batch tracking
        entirely, so they are all live calls (``batch = 0``).
        """
        async with self._db.execute("PRAGMA table_info(llm_usage)") as cur:
            existing = {row[1] for row in await cur.fetchall()}
        if not existing or "batch" in existing:
            return  # fresh DB (schema.sql builds it), or already migrated
        await self._db.executescript(
            """
            CREATE TABLE llm_usage_rebuild (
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
            INSERT INTO llm_usage_rebuild
                (user_id, date, model, label, batch, input_tokens, output_tokens,
                 cache_read_tokens, cache_creation_tokens)
            SELECT user_id, date, model, label, 0, input_tokens, output_tokens,
                   cache_read_tokens, cache_creation_tokens
            FROM llm_usage;
            DROP TABLE llm_usage;
            ALTER TABLE llm_usage_rebuild RENAME TO llm_usage;
            """
        )
        await self._db.commit()

    async def _widen_learning_note_kinds(self) -> None:
        """Admit the ``observation`` note kind on a database that predates it.

        ``student_learning_notes.kind`` carries a CHECK constraint, and unlike every
        ``ADD COLUMN`` migration here this cannot be patched in place: ``schema.sql``
        runs with ``CREATE TABLE IF NOT EXISTS`` so it never revisits a table an
        earlier release created, and SQLite cannot ``ALTER`` a CHECK. The table is
        therefore rebuilt and copied, the same shape as
        ``_add_llm_usage_batch_column``.

        Without it, every summarisation pass emitting a freeform observation raises
        IntegrityError at note persistence — the common path, not an edge case.

        Guarded by reading the constraint back out of ``sqlite_master``: ``PRAGMA
        table_info`` cannot see a CHECK, and there is no schema-version table.
        """
        async with self._db.execute(
            "SELECT sql FROM sqlite_master"
            " WHERE type = 'table' AND name = 'student_learning_notes'"
        ) as cur:
            row = await cur.fetchone()
        if row is None or not row[0]:
            return  # fresh DB; schema.sql builds it with the widened CHECK
        if "observation" in row[0]:
            return  # already migrated
        # The leading DROP matters. If an earlier attempt died between the copy and
        # the rename, the original table survives (the DROP comes after the INSERT)
        # but an orphaned rebuild table is left behind — and then every subsequent
        # start fails on CREATE TABLE and the server never comes up, turning a
        # recoverable blip into an outage.
        await self._db.executescript(
            """
            DROP TABLE IF EXISTS student_learning_notes_rebuild;
            CREATE TABLE student_learning_notes_rebuild (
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
            INSERT INTO student_learning_notes_rebuild
                (id, note_uid, user_id, course_run_id, module_id, objective_id,
                 criterion_id, kind, body, evidence_excerpt, status, conv_id,
                 session_id, source_json, created_at, updated_at)
            SELECT id, note_uid, user_id, course_run_id, module_id, objective_id,
                   criterion_id, kind, body, evidence_excerpt, status, conv_id,
                   session_id, source_json, created_at, updated_at
            FROM student_learning_notes;
            DROP TABLE student_learning_notes;
            ALTER TABLE student_learning_notes_rebuild RENAME TO student_learning_notes;
            CREATE INDEX IF NOT EXISTS idx_learning_notes_user
                ON student_learning_notes(user_id, course_run_id);
            CREATE INDEX IF NOT EXISTS idx_learning_notes_kind
                ON student_learning_notes(user_id, kind, status);
            """
        )
        await self._db.commit()
        logger.info("migrated: student_learning_notes.kind now admits 'observation'")

    async def _add_missing_batch_job_columns(self) -> None:
        """Add llm_batch_jobs columns introduced after the table first shipped.

        ``schema.sql`` is applied with ``CREATE TABLE IF NOT EXISTS``, so a table
        an earlier run already created never picks up new columns. SQLite has no
        ``ADD COLUMN IF NOT EXISTS``, so compare against ``PRAGMA table_info``.
        """
        wanted = {
            "provider_submitted_at": "INTEGER",
            "provider_completed_at": "INTEGER",
            "item_meta_json": "TEXT NOT NULL DEFAULT '{}'",
        }
        async with self._db.execute("PRAGMA table_info(llm_batch_jobs)") as cur:
            existing = {row[1] for row in await cur.fetchall()}
        if not existing:  # table absent entirely (fresh DB handles it via schema.sql)
            return
        added = False
        for column, decl in wanted.items():
            if column not in existing:
                await self._db.execute(
                    f"ALTER TABLE llm_batch_jobs ADD COLUMN {column} {decl}"
                )
                added = True
        if added:
            await self._db.commit()

    async def _add_missing_runner_image_columns(self) -> None:
        """Add the runner-image selection columns to tables that predate them.

        ``schema.sql`` runs with ``CREATE TABLE IF NOT EXISTS``, so tables an
        earlier version already created never pick up new columns. Same shape as
        ``_add_missing_batch_job_columns``: SQLite has no ``ADD COLUMN IF NOT
        EXISTS``, so compare against ``PRAGMA table_info``.

        The columns are plain nullable INTEGERs rather than declared REFERENCES:
        ``ALTER TABLE ... ADD COLUMN`` cannot add a foreign key in SQLite, so a
        fresh DB (which gets the FK from schema.sql) and a migrated one would
        otherwise disagree. NULL means "inherit / use the default" everywhere.
        """
        wanted = {
            "course_sections": {"runner_image_id": "INTEGER"},
            "course_modules": {"runner_image_id": "INTEGER"},
            "exercises": {"runner_image_id": "INTEGER"},
        }
        added = False
        for table, columns in wanted.items():
            async with self._db.execute(f"PRAGMA table_info({table})") as cur:
                existing = {row[1] for row in await cur.fetchall()}
            if not existing:  # table absent entirely; schema.sql handles it
                continue
            for column, decl in columns.items():
                if column not in existing:
                    await self._db.execute(
                        f"ALTER TABLE {table} ADD COLUMN {column} {decl}"
                    )
                    added = True
        if added:
            await self._db.commit()

    async def _add_missing_assignment_columns(self) -> None:
        """Add later assignment/digest columns to tables that predate them.

        Same shape as ``_add_missing_batch_job_columns``. All are nullable or
        defaulted, so existing rows read as "not recorded": a digest with no
        ``source_hash`` is never reported stale, since nothing says what it was
        built from.
        """
        wanted = {
            "assignment_digests": {"source_hash": "TEXT"},
            "course_assignments": {
                "synopsis": "TEXT NOT NULL DEFAULT ''",
                "aliases_json": "TEXT NOT NULL DEFAULT '[]'",
            },
        }
        added = False
        for table, columns in wanted.items():
            async with self._db.execute(f"PRAGMA table_info({table})") as cur:
                existing = {row[1] for row in await cur.fetchall()}
            if not existing:  # table absent entirely; schema.sql handles it
                continue
            for column, decl in columns.items():
                if column not in existing:
                    await self._db.execute(
                        f"ALTER TABLE {table} ADD COLUMN {column} {decl}"
                    )
                    added = True
        if added:
            await self._db.commit()

    async def _add_missing_runner_image_build_columns(self) -> None:
        """Add the build-input columns to a ``runner_images`` table that predates them.

        Same shape as ``_add_missing_batch_job_columns``. Both are "absent"
        defaults on an existing row — no declared platform (infer it, as before)
        and no tool checks (smoke-test Python and Bash only, as before) — so
        every image already built keeps its exact current behaviour.
        """
        wanted = {
            "platform": "TEXT",
            "tool_checks_json": "TEXT NOT NULL DEFAULT '[]'",
        }
        async with self._db.execute("PRAGMA table_info(runner_images)") as cur:
            existing = {row[1] for row in await cur.fetchall()}
        if not existing:  # table absent entirely; schema.sql handles it
            return
        added = False
        for column, decl in wanted.items():
            if column not in existing:
                await self._db.execute(
                    f"ALTER TABLE runner_images ADD COLUMN {column} {decl}"
                )
                added = True
        if added:
            await self._db.commit()

    async def _add_missing_exercise_authoring_columns(self) -> None:
        """Add later authoring columns to an ``exercises`` table that predates them.

        Same shape as ``_add_missing_batch_job_columns``: ``schema.sql`` is applied
        with ``CREATE TABLE IF NOT EXISTS``, so a table an earlier run created never
        picks up new columns, and SQLite has no ``ADD COLUMN IF NOT EXISTS``.

        The NOT NULL columns carry defaults, which is what lets ``ADD COLUMN``
        backfill existing rows in one statement — every other kind reads them as
        "absent" (empty list / the default budget) without a data migration.
        """
        wanted = {
            "invocation_contract": "TEXT",
            "decision_points_json": "TEXT NOT NULL DEFAULT '[]'",
            "hidden_checks_json": "TEXT NOT NULL DEFAULT '[]'",
            "submission_limit": "INTEGER NOT NULL DEFAULT 3",
            "reference_solution": "TEXT",
            "promoted_from_exercise_id": "INTEGER",
            "evidence_scope_json": "TEXT NOT NULL DEFAULT '{}'",
        }
        async with self._db.execute("PRAGMA table_info(exercises)") as cur:
            existing = {row[1] for row in await cur.fetchall()}
        if not existing:  # table absent entirely; schema.sql handles it
            return
        added = False
        for column, decl in wanted.items():
            if column not in existing:
                await self._db.execute(
                    f"ALTER TABLE exercises ADD COLUMN {column} {decl}"
                )
                added = True
        if added:
            await self._db.commit()

    async def _create_session_search_indexes(self) -> None:
        """Owner/exercise indexes for the manager's cross-student history search.

        Built here rather than in ``schema.sql`` for the reason
        ``_create_exercise_slug_index`` is: the script runs *before* the
        evolved-column migrations, and `CREATE TABLE IF NOT EXISTS` never
        revisits a table an earlier release created. Each index is skipped when
        its column is absent — an index is an optimisation, and failing the whole
        connect over one would be a far worse outcome than a slower query.
        """
        async with self._db.execute("PRAGMA table_info(sessions)") as cur:
            columns = {row[1] for row in await cur.fetchall()}
        for column, name in (("user_id", "idx_sessions_user"), ("exercise_id", "idx_sessions_exercise")):
            if column in columns:
                await self._db.execute(
                    f"CREATE INDEX IF NOT EXISTS {name} ON sessions({column})"
                )
        await self._db.commit()

    async def _create_exercise_slug_index(self) -> None:
        """One slug per course run, for the exercises a package actually carries.

        Slug is an exercise's identity in a course package: two rows sharing one
        make the export invalid (the importer rejects duplicate slugs) and collide
        the files the exporter names after them. The index is partial because two
        row kinds legitimately reuse a slug — a **test draft** is a scratch copy of
        the exercise being edited, and a **user-scoped** custom exercise belongs to
        one student rather than to the run.

        Lives here rather than in ``schema.sql`` because that file is executed on
        every connect: a deployment that already collected duplicates has to keep
        opening. Such a database is left exactly as it is — rewriting a manager's
        slugs at startup would silently break links held elsewhere — and the route
        check stops the count from growing.
        """
        try:
            await self._db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS ux_exercises_course_run_slug"
                " ON exercises (course_run_id, slug)"
                " WHERE slug IS NOT NULL AND course_run_id IS NOT NULL"
                " AND COALESCE(is_test_draft, 0) = 0 AND target_user_id IS NULL"
            )
            await self._db.commit()
        except aiosqlite.IntegrityError:
            async with self._db.execute(
                "SELECT course_run_id, slug, COUNT(*) FROM exercises"
                " WHERE slug IS NOT NULL AND course_run_id IS NOT NULL"
                " AND COALESCE(is_test_draft, 0) = 0 AND target_user_id IS NULL"
                " GROUP BY course_run_id, slug HAVING COUNT(*) > 1"
            ) as cur:
                clashes = await cur.fetchall()
            logger.warning(
                "exercise slug uniqueness not enforced: duplicate slugs already in"
                " this database (%s). Course export/import of the affected run(s)"
                " will fail until one of each pair is renamed.",
                ", ".join(f"run {run_id}: {slug!r} x{count}" for run_id, slug, count in clashes),
            )

    async def _seed_builtin_runner_image(self) -> None:
        from .runner_image_repository import seed_builtin_image

        await seed_builtin_image(self._db)

    async def _reset_stale_pipeline_statuses(self) -> None:
        """Release any pipeline_status='running' left over from a previous run.

        Cleared rather than marked 'failed': a restart mid-summarisation is not a
        summarisation failure, and 'failed' is now terminal (the sweep skips it,
        awaiting a manager). Writing it here would strand every session that
        happened to be in flight behind a manual retry. Clearing puts them back
        on the sweep's candidate list, which is what a backstop is for.
        """
        await self._db.execute(
            "UPDATE sessions SET pipeline_status = NULL WHERE pipeline_status = 'running'"
        )
        await self._db.commit()

    async def _add_missing_session_pipeline_columns(self) -> None:
        """Add the parked-failure columns to a `sessions` table that predates them."""
        wanted = {
            "pipeline_error": "TEXT",
            "pipeline_attempts": "INTEGER NOT NULL DEFAULT 0",
        }
        async with self._db.execute("PRAGMA table_info(sessions)") as cur:
            existing = {row[1] for row in await cur.fetchall()}
        if not existing:
            return
        added = False
        for column, decl in wanted.items():
            if column not in existing:
                await self._db.execute(
                    f"ALTER TABLE sessions ADD COLUMN {column} {decl}"
                )
                added = True
        if added:
            await self._db.commit()

    async def _add_missing_evolved_columns(self) -> None:
        """Bring every table in ``_EVOLVED_COLUMNS`` up to the current schema.

        The per-table predecessors of this method (batch jobs, runner images,
        exercise authoring, session pipeline) each hand-rolled the same three
        steps, which is how eight columns across seven tables came to be missed:
        adding one to ``schema.sql`` looks complete on a fresh database. Driving
        it from one table gives the next added column a single place to go.
        """
        for table, wanted in _EVOLVED_COLUMNS.items():
            async with self._db.execute(f"PRAGMA table_info({table})") as cur:
                existing = {row[1] for row in await cur.fetchall()}
            if not existing:  # table absent entirely; schema.sql handles it
                continue
            added = False
            for column, decl in wanted.items():
                if column not in existing:
                    await self._db.execute(
                        f"ALTER TABLE {table} ADD COLUMN {column} {decl}"
                    )
                    logger.info("migrated: added %s.%s", table, column)
                    added = True
            if added:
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
            " exercise_id, topic_uid, archived, testout_objective_id,"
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
                archived=bool(r[7]), testout_objective_id=r[8],
                is_test_run=bool(r[9]), test_seq=r[10],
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
            " exercise_id, topic_uid, archived, testout_objective_id,"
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
            archived=bool(row[7]), testout_objective_id=row[8],
            is_test_run=bool(row[9]), test_seq=row[10],
            learning_signal=bool(row[11]),
            learning_signal_objective_slugs=json.loads(row[12]) if row[12] else None,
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

    async def archive_session(self, conv_id: str) -> None:
        await self._conn.execute(
            "UPDATE sessions SET archived = 1 WHERE conv_id = ?",
            (conv_id,),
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
            " exercise_id, topic_uid, archived"
            " FROM sessions WHERE exercise_id = ? AND archived = 0"
            " AND (is_test_run = 0 OR is_test_run IS NULL)",
            (exercise_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [
            Session(
                conv_id=r[0], kind=r[1], parent_conv_id=r[2], user_id=r[3],
                created_at=r[4], exercise_id=r[5], topic_uid=r[6],
                archived=bool(r[7]),
            )
            for r in rows
        ]

    async def list_sessions_for_exercise_user(
        self, user_id: str, exercise_id: int
    ) -> list[Session]:
        async with self._conn.execute(
            "SELECT conv_id, kind, parent_conv_id, user_id, created_at,"
            " exercise_id, topic_uid, archived"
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
                archived=bool(r[7]),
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

    async def append_popup_marker_if_absent(
        self, parent_conv_id: str, popup_conv_id: str
    ) -> Message | None:
        """Append a display-only ``popup_marker`` row to ``parent_conv_id`` that
        references ``popup_conv_id``, unless one already exists for that popup.

        Idempotent per (parent, popup) so a popup reconnect doesn't add a second
        marker. The row's ``content`` carries the popup conv_id so the client can
        open its read-only transcript. Returns the inserted row, or None when a
        marker for that popup is already present.
        """
        ts = _now_iso()
        cur = await self._conn.execute(
            "INSERT INTO messages (conv_id, role, content, ts, hidden)"
            " SELECT ?, ?, ?, ?, 0"
            " WHERE NOT EXISTS ("
            "   SELECT 1 FROM messages"
            "   WHERE conv_id = ? AND role = ? AND content = ?"
            " )",
            (
                parent_conv_id, POPUP_MARKER_ROLE, popup_conv_id, ts,
                parent_conv_id, POPUP_MARKER_ROLE, popup_conv_id,
            ),
        )
        await self._conn.commit()
        if cur.rowcount == 0:
            return None
        return Message(
            id=cur.lastrowid or 0, role=POPUP_MARKER_ROLE, content=popup_conv_id, ts=ts,
        )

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
                   MAX(m.ts) AS last_message_at, s.starred
            FROM sessions s
            LEFT JOIN messages m ON m.conv_id = s.conv_id
            WHERE s.kind = ? AND s.user_id = ? AND (s.archived = 0 OR s.archived IS NULL)
            GROUP BY s.conv_id
            ORDER BY s.starred DESC, last_message_at DESC NULLS LAST, s.created_at DESC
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
                starred=bool(r[4]),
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

    async def search_exercise_history(
        self,
        *,
        conv_id: str | None = None,
        user_id: int | None = None,
        kind: str | None = None,
        module_id: int | None = None,
        exercise_id: int | None = None,
        q: str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        include_unprocessed: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> ExerciseHistoryPage:
        """The manager's cross-student session search: every filter optional, ANDed.

        Same population as ``list_exercise_history`` — processed, non-test,
        non-popup sessions — with two deliberate exits from it:

        * ``conv_id`` is a *lookup*, not a filter. It matches one session exactly
          and ignores every other argument, baseline predicates included. A
          session id shared out of band is usually shared *because* something went
          wrong with that session, so filtering it the ordinary way would return
          nothing in precisely the case the search exists for.
        * ``include_unprocessed`` drops the same three predicates for browsing.

        ``created_from``/``created_to`` are inclusive ``YYYY-MM-DD`` bounds
        compared against ``created_at``'s date prefix, so the day boundary is the
        one the timestamp was stored in (UTC), not the reader's.
        """
        where: list[str] = []
        params: list[object] = []

        if conv_id is not None and conv_id.strip():
            where.append("s.conv_id = ?")
            params.append(conv_id.strip())
        else:
            if not include_unprocessed:
                where += [
                    "(s.is_test_run = 0 OR s.is_test_run IS NULL)",
                    "s.last_summarized_message_id > 0",
                    "s.kind != 'mentor'",
                ]
            if user_id is not None:
                where.append("s.user_id = ?")
                params.append(user_id)
            if kind is not None:
                where.append("s.kind = ?")
                params.append(kind)
            if exercise_id is not None:
                where.append("s.exercise_id = ?")
                params.append(exercise_id)
            if module_id is not None:
                # Sessions with no exercise (mentor chats) have no module and drop out.
                where.append("e.module_id = ?")
                params.append(module_id)
            if q is not None and q.strip():
                # LIKE's own wildcards are escaped: a manager searching "100%"
                # means the characters, not "anything after 100".
                needle = "%" + _escape_like(q.strip().lower()) + "%"
                where.append(
                    "(LOWER(e.title) LIKE ? ESCAPE '\\'"
                    " OR LOWER(s.conversation_title) LIKE ? ESCAPE '\\')"
                )
                params += [needle, needle]
            if created_from is not None:
                where.append("substr(s.created_at, 1, 10) >= ?")
                params.append(created_from)
            if created_to is not None:
                where.append("substr(s.created_at, 1, 10) <= ?")
                params.append(created_to)

        from_clause = """
            FROM sessions s
            LEFT JOIN exercises e ON e.id = s.exercise_id
            LEFT JOIN course_modules cm ON cm.id = e.module_id
            LEFT JOIN users u ON u.id = s.user_id
        """
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""

        async with self._conn.execute(
            f"SELECT COUNT(*) {from_clause} {where_sql}", tuple(params)
        ) as cur:
            total = (await cur.fetchone())[0]

        async with self._conn.execute(
            f"""
            SELECT s.conv_id, s.kind, s.conversation_title, s.exercise_id,
                   e.title AS exercise_title, e.module_id, cm.title AS module_title,
                   s.user_id, u.username, u.preferred_name, s.created_at,
                   (SELECT MAX(m.ts) FROM messages m WHERE m.conv_id = s.conv_id)
                       AS last_message_at,
                   s.archived, s.last_summarized_message_id, s.is_test_run
            {from_clause}
            {where_sql}
            ORDER BY s.created_at DESC, s.conv_id DESC
            LIMIT ? OFFSET ?
            """,
            (*params, limit, offset),
        ) as cur:
            rows = await cur.fetchall()

        return ExerciseHistoryPage(
            items=[
                ExerciseHistoryMatch(
                    conv_id=r[0],
                    kind=r[1],
                    title=r[2] or r[4],
                    exercise_id=r[3],
                    exercise_title=r[4],
                    module_id=r[5],
                    module_title=r[6],
                    user_id=r[7],
                    username=r[8],
                    preferred_name=r[9],
                    created_at=r[10],
                    last_message_at=r[11],
                    archived=bool(r[12]),
                    processed=(r[13] or 0) > 0,
                    is_test_run=bool(r[14]),
                )
                for r in rows
            ],
            total=total,
        )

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

    # Kinds whose editor the *student* writes in. Office hours and predict & run
    # both hold a read-only editor — the persona's illustration and the manager's
    # snippet respectively — so their snapshots are not the student's code and
    # must never be handed back as such.
    STUDENT_AUTHORED_CODE_KINDS = ("pair_coder", "broken_code", "ai_assisted_dev")

    async def get_code_snapshot_for_exercise(
        self, user_id: str, exercise_id: int
    ) -> tuple[str, str] | None:
        """Return (language, code) from the most recent student-authored session
        for this user+exercise."""
        placeholders = ",".join("?" for _ in self.STUDENT_AUTHORED_CODE_KINDS)
        async with self._conn.execute(
            "SELECT code_snapshot_language, code_snapshot_content"
            " FROM sessions"
            f" WHERE user_id = ? AND exercise_id = ? AND kind IN ({placeholders})"
            "   AND code_snapshot_content IS NOT NULL"
            " ORDER BY created_at DESC LIMIT 1",
            (user_id, exercise_id, *self.STUDENT_AUTHORED_CODE_KINDS),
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

    async def get_pipeline_status(self, conv_id: str) -> str | None:
        """The session's current pipeline status, or None if never run.

        Read by ``maybe_run_pipeline`` to avoid re-queueing work that is already
        in flight on a batch — a queued session holds its watermark, so the
        watermark check alone cannot tell "not started" from "waiting".
        """
        async with self._conn.execute(
            "SELECT pipeline_status FROM sessions WHERE conv_id = ?", (conv_id,)
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row else None

    async def set_pipeline_status(self, conv_id: str, status: str) -> None:
        """Set the status, clearing any parked failure once 'complete' is reached.

        A session that finally summarises has no failure left to report, and
        leaving the reason and the attempt count behind would keep it in the
        manager's queue after the problem is gone.
        """
        if status == "complete":
            await self._conn.execute(
                "UPDATE sessions SET pipeline_status = ?, pipeline_error = NULL,"
                " pipeline_attempts = 0 WHERE conv_id = ?",
                (status, conv_id),
            )
        else:
            await self._conn.execute(
                "UPDATE sessions SET pipeline_status = ? WHERE conv_id = ?",
                (status, conv_id),
            )
        await self._conn.commit()

    async def record_pipeline_failure(self, conv_id: str, error: str) -> None:
        """Park the session: record why it failed and count the attempt.

        Terminal by design. The provider SDKs already retry transport failures
        internally, so what reaches here is either an outage that outlived those
        retries or something deterministic (context overflow, an unparseable
        response) that will fail identically forever. Re-firing it every sweep
        bills a student for attempts that cannot succeed, so the next attempt is
        a manager's decision — see ``list_parked_pipeline_failures``.
        """
        await self._conn.execute(
            "UPDATE sessions SET pipeline_status = 'failed', pipeline_error = ?,"
            " pipeline_attempts = pipeline_attempts + 1 WHERE conv_id = ?",
            (error, conv_id),
        )
        await self._conn.commit()

    async def clear_pipeline_failure(self, conv_id: str) -> None:
        """Release a parked session for one more attempt (the manager's retry).

        The attempt count is deliberately kept: it is the evidence for whether a
        failure class ever turns into a success, which is the question a retry
        button exists to answer.
        """
        await self._conn.execute(
            "UPDATE sessions SET pipeline_status = NULL, pipeline_error = NULL"
            " WHERE conv_id = ? AND pipeline_status = 'failed'",
            (conv_id,),
        )
        await self._conn.commit()

    async def get_pipeline_attempts(self, conv_id: str) -> int:
        """Failed summarisation attempts on this session, parked or not.

        Survives a retry so the manager can see a failure class that has now
        cost several attempts and never succeeded.
        """
        async with self._conn.execute(
            "SELECT pipeline_attempts FROM sessions WHERE conv_id = ?", (conv_id,)
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row else 0

    async def get_pipeline_failure(self, conv_id: str) -> PipelineFailure | None:
        """The session's parked failure, or None if it is not parked."""
        async with self._conn.execute(
            "SELECT pipeline_attempts, pipeline_error FROM sessions"
            " WHERE conv_id = ? AND pipeline_status = 'failed'",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return PipelineFailure(conv_id=conv_id, attempts=row[0], error=row[1] or "")

    async def list_parked_pipeline_failures(self) -> list[ParkedPipelineFailure]:
        """Every session awaiting a manager's decision, oldest failure first.

        Manager test runs never reach the pipeline, so one can only be parked by
        a direct write; excluded anyway so the queue is student work only.
        """
        async with self._conn.execute(
            """
            SELECT s.conv_id, s.kind, s.pipeline_attempts, s.pipeline_error,
                   u.username, e.title, MAX(m.ts) AS ended_at
            FROM sessions s
            LEFT JOIN users u ON u.id = s.user_id
            LEFT JOIN exercises e ON e.id = s.exercise_id
            LEFT JOIN messages m ON m.conv_id = s.conv_id
            WHERE s.pipeline_status = 'failed'
              AND (s.archived = 0 OR s.archived IS NULL)
              AND (s.is_test_run = 0 OR s.is_test_run IS NULL)
            GROUP BY s.conv_id
            ORDER BY ended_at ASC
            """
        ) as cur:
            rows = await cur.fetchall()
        return [
            ParkedPipelineFailure(
                conv_id=r[0], kind=r[1], attempts=r[2], error=r[3] or "",
                username=r[4], exercise_title=r[5], ended_at=r[6],
            )
            for r in rows
        ]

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

    async def set_sweep_settled_message_id(self, conv_id: str, message_id: int) -> None:
        """Record the message id up to which the sweep has evaluated this session
        and found nothing to summarize (too few new turns). Advances only, so a
        stale lower value can't un-settle a session already resolved higher up."""
        await self._conn.execute(
            "UPDATE sessions SET sweep_settled_message_id = ? WHERE conv_id = ?"
            " AND ? > sweep_settled_message_id",
            (message_id, conv_id, message_id),
        )
        await self._conn.commit()

    async def list_sessions_with_unsummarised_messages(
        self, limit: int = 50, *, exclude_conv_ids: Sequence[str] | None = None
    ) -> list[tuple[str, str | None]]:
        """Return (conv_id, user_id) for non-archived sessions with unresolved
        messages: newest message id exceeds BOTH the summary watermark
        (last_summarized_message_id) and the sweep-settled high-water mark
        (sweep_settled_message_id, set when a wrapped-up session had too few
        turns to summarize). Settling stops abandoned sub-threshold sessions from
        recirculating every interval; new messages push max_id past it, so a
        session the student returns to is re-included automatically.

        Ordered by the id of the newest unresolved message (``max_id``), **oldest
        first**, so the backlog drains from the front and the limit can never
        strand a session indefinitely. Newest-first was safe while the sweep only
        backstopped the live end/disconnect trigger; it is not now that the sweep
        is the *sole* trigger for socket-drop summarisation (see `sweep.py`),
        because the newest sessions are exactly the ones still in progress and
        least ready to summarise.

        Everything the sweep would refuse is excluded here rather than after the
        limit has been applied, so a full window is a window of real work:

        - ``exclude_conv_ids`` — sessions with a live socket. Selecting them and
          skipping them in Python let a cohort of students chatting at once
          occupy every slot while a finished session waited forever.
        - ``pipeline_status='failed'`` — parked for a manager (see
          ``chat_service.maybe_run_pipeline``). Re-firing these every interval
          re-bills a summary that has already proved it cannot succeed.
          ``'deferred_cap'`` is deliberately *not* excluded: it is a deferral
          that costs nothing and clears itself when the spend period rolls over.
        - kinds and owners the pipeline refuses outright (see the predicates
          below). These never settle a watermark, because they return before the
          too-few-turns branch that sets one, so anything left selectable here is
          selected *forever* — and since the ordering is oldest-first and their
          newest message id never moves, they accumulate at the front of the
          window and eventually starve real work out of a capped pass.

        Sessions with no messages are excluded (the INNER JOIN drops them).
        """
        excluded = list(exclude_conv_ids or ())
        placeholders = ",".join("?" for _ in excluded)
        not_in_clause = f" AND s.conv_id NOT IN ({placeholders})" if excluded else ""
        async with self._conn.execute(
            f"""
            SELECT s.conv_id, s.user_id
            FROM sessions s
            JOIN (
                SELECT conv_id, MAX(id) AS max_id
                FROM messages
                GROUP BY conv_id
            ) m ON m.conv_id = s.conv_id
            WHERE m.max_id > s.last_summarized_message_id
              AND m.max_id > s.sweep_settled_message_id
              AND (s.archived = 0 OR s.archived IS NULL)
              AND (s.is_test_run = 0 OR s.is_test_run IS NULL)
              AND (s.pipeline_status IS NULL OR s.pipeline_status != 'failed')
              -- Kinds the pipeline refuses outright. In-session mentor popups
              -- are summarised as part of their parent exercise session, so
              -- their own watermark never advances; the playground has no
              -- persona to summarise at all. Left in the window either would be
              -- selected every interval forever, and a busy deployment's limit
              -- is a scarce resource.
              AND s.kind NOT IN ('mentor', 'playground')
              -- Mentor-standalone sessions are summarised only once the mentor
              -- flags a learning signal. Excluded here rather than settled by a
              -- watermark: the flag is set mid-conversation, sometimes on the
              -- last message, and a settle mark at that id would strand the
              -- session for good. As a query predicate the next pass sees it.
              AND (s.kind != 'mentor_standalone' OR s.learning_signal = 1)
              -- Manager-owned sessions never write student learning evidence
              -- (`chat_service._owner_is_manager`). `is_test_run` above catches
              -- only the exercise-preview subset; a manager's own practice run
              -- and their "view as user" session carry no flag of their own.
              AND NOT EXISTS (
                  SELECT 1 FROM users u
                  WHERE u.id = s.user_id AND u.role = 'manager'
              )
              {not_in_clause}
            ORDER BY m.max_id ASC
            LIMIT ?
            """,
            (*excluded, limit),
        ) as cur:
            rows = await cur.fetchall()
        return [(r[0], r[1]) for r in rows]

    async def count_sessions_by_kind_and_pipeline_status(self) -> list[tuple[str, str, int]]:
        """(session kind, pipeline status, count) across all non-archived sessions.

        Feeds the manager's summarisation-backlog panel. Sessions never put
        through the pipeline carry a NULL status, reported as 'none' so the
        panel can show untouched work rather than silently omitting it.
        """
        async with self._conn.execute(
            """SELECT kind, COALESCE(pipeline_status, 'none') AS status, COUNT(*)
               FROM sessions
               WHERE COALESCE(archived, 0) = 0
               GROUP BY kind, status
               ORDER BY kind, status"""
        ) as cur:
            rows = await cur.fetchall()
        return [(row[0], row[1], row[2]) for row in rows]

    async def list_user_sessions_awaiting_summary(self, user_id: str) -> list[tuple]:
        """(conv_id, kind, exercise_title, ended_at) for this user's queued sessions.

        Newest first, keyed off the last message rather than session creation:
        "ended at" is when the student actually stopped working, which is what
        the awaiting-summary list shows.

        Mentor popups are excluded — they are summarised as part of their parent
        session and were never opened as a session in their own right, so
        listing them would be noise a student cannot act on.
        """
        async with self._conn.execute(
            """
            SELECT s.conv_id, s.kind, e.title AS exercise_title,
                   MAX(m.ts) AS ended_at
            FROM sessions s
            LEFT JOIN messages m ON m.conv_id = s.conv_id
            LEFT JOIN exercises e ON e.id = s.exercise_id
            WHERE s.user_id = ?
              AND s.pipeline_status = 'queued'
              AND s.kind != 'mentor'
              AND (s.is_test_run = 0 OR s.is_test_run IS NULL)
            GROUP BY s.conv_id
            ORDER BY ended_at DESC
            """,
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [(r[0], r[1], r[2], r[3]) for r in rows]

    async def count_user_sessions_awaiting_summary(self, user_id: str) -> int:
        """How many of this user's sessions are queued for a deferred summary.

        Distinct from ``get_user_running_pipeline``: a queued session is waiting
        on a batch window measured in hours, so the UI warns rather than blocks.
        """
        async with self._conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE user_id = ? AND pipeline_status = 'queued'",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row else 0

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
            "UPDATE sessions SET archived = 1 WHERE conv_id = ?",
            (conv_id,),
        )
        await self._conn.commit()
        return True
