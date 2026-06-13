"""Retention purge: age out conversation-level data, keep derived state.

The purge deletes sessions/messages/audit logs/hidden-test runs and the
per-session manager analytics that FK to them, while preserving the derived
per-objective rollup (learning_evidence_events, student_objective_states,
manager_student_profiles) and operational data (llm_usage).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import aiosqlite
import pytest

from mira.storage.retention import purge_expired_conversation_data

SCHEMA_PATH = (
    Path(__file__).resolve().parents[1] / "src" / "mira" / "storage" / "schema.sql"
)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


async def _make_db(path: Path) -> aiosqlite.Connection:
    conn = await aiosqlite.connect(path)
    await conn.execute("PRAGMA foreign_keys = ON")
    await conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    await conn.commit()
    return conn


async def _seed_user(conn: aiosqlite.Connection, uid: int, username: str) -> None:
    await conn.execute(
        "INSERT INTO users (id, username, hashed_password, role, created_at)"
        " VALUES (?, ?, 'x', 'user', ?)",
        (uid, username, _iso(datetime.now(timezone.utc))),
    )


async def _seed_session(
    conn: aiosqlite.Connection, conv_id: str, uid: int, created_at: str, kind: str = "student"
) -> None:
    await conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at) VALUES (?, ?, ?, ?)",
        (conv_id, kind, uid, created_at),
    )


@pytest.fixture
async def conn(tmp_path):
    c = await _make_db(tmp_path / "ret.sqlite")
    yield c
    await c.close()


async def test_purge_disabled_when_retention_empty(conn):
    """retention_days = '' (or None) is a no-op."""
    old = _iso(datetime.now(timezone.utc) - timedelta(days=400))
    await _seed_user(conn, 1, "alice")
    await _seed_session(conn, "office_hours:old", 1, old)
    await conn.commit()

    deleted = await purge_expired_conversation_data(conn, retention_days=None)
    assert deleted == 0
    deleted = await purge_expired_conversation_data(conn, retention_days=0)
    assert deleted == 0

    async with conn.execute("SELECT COUNT(*) FROM sessions") as cur:
        (n,) = await cur.fetchone()
    assert n == 1


async def test_purge_deletes_old_sessions_and_messages(conn):
    now = datetime.now(timezone.utc)
    old = _iso(now - timedelta(days=100))
    recent = _iso(now - timedelta(days=5))
    await _seed_user(conn, 1, "alice")
    await _seed_session(conn, "office_hours:old", 1, old)
    await _seed_session(conn, "office_hours:recent", 1, recent)
    for conv in ("office_hours:old", "office_hours:recent"):
        await conn.execute(
            "INSERT INTO messages (conv_id, role, content, ts) VALUES (?, 'user', 'hi', ?)",
            (conv, old),
        )
    await conn.commit()

    deleted = await purge_expired_conversation_data(conn, retention_days=30)
    assert deleted == 1  # one session purged

    async with conn.execute("SELECT conv_id FROM sessions ORDER BY conv_id") as cur:
        rows = [r[0] for r in await cur.fetchall()]
    assert rows == ["office_hours:recent"]

    async with conn.execute(
        "SELECT COUNT(*) FROM messages WHERE conv_id = 'office_hours:old'"
    ) as cur:
        (n,) = await cur.fetchone()
    assert n == 0
    async with conn.execute(
        "SELECT COUNT(*) FROM messages WHERE conv_id = 'office_hours:recent'"
    ) as cur:
        (n,) = await cur.fetchone()
    assert n == 1


async def test_purge_removes_per_session_analytics(conn):
    now = datetime.now(timezone.utc)
    old = _iso(now - timedelta(days=100))
    # hidden_test_runs.exercise_id FK — seed off so we don't need full course tree.
    # PRAGMA must precede any DML (it's a no-op inside an open transaction).
    await conn.execute("PRAGMA foreign_keys = OFF")
    await _seed_user(conn, 1, "alice")
    await _seed_session(conn, "office_hours:old", 1, old)
    await conn.execute(
        "INSERT INTO session_summaries"
        " (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES (?, ?, 'student', 's1', 'sum', ?)",
        ("office_hours:old", 1, old),
    )
    await conn.execute(
        "INSERT INTO manager_session_insights"
        " (conv_id, user_id, session_kind, summary_text, exercise_outcome,"
        "  effectiveness, difficulty_topics, concerns, engagement_signals, created_at, updated_at)"
        " VALUES (?, ?, 'student', 'sum', 'none', 'ok', '[]', '[]', '[]', ?, ?)",
        ("office_hours:old", 1, old, old),
    )
    await conn.execute(
        "INSERT INTO manager_concern_flags"
        " (user_id, conv_id, category, severity, description, evidence_excerpt, created_at)"
        " VALUES (?, ?, 'stress', 'low', 'd', 'e', ?)",
        (1, "office_hours:old", old),
    )
    await conn.execute(
        "INSERT INTO hidden_test_runs"
        " (run_uid, conv_id, exercise_id, user_id, code_snapshot, test_code,"
        "  exit_code, status, created_at)"
        " VALUES ('r1', ?, 1, 1, 'c', 't', 0, 'passed', ?)",
        ("office_hours:old", old),
    )
    await conn.execute(
        "INSERT INTO pipeline_audit_logs"
        " (audit_uid, pipeline_name, conv_id, user_id, status, created_at)"
        " VALUES ('a1', 'summarizer', ?, 1, 'succeeded', ?)",
        ("office_hours:old", old),
    )
    await conn.commit()
    await conn.execute("PRAGMA foreign_keys = ON")

    await purge_expired_conversation_data(conn, retention_days=30)

    for table in (
        "session_summaries",
        "manager_session_insights",
        "manager_concern_flags",
        "hidden_test_runs",
        "pipeline_audit_logs",
    ):
        async with conn.execute(f"SELECT COUNT(*) FROM {table}") as cur:
            (n,) = await cur.fetchone()
        assert n == 0, f"{table} not purged"

    # FK integrity after purge
    async with conn.execute("PRAGMA foreign_key_check") as cur:
        violations = await cur.fetchall()
    assert violations == []


async def test_purge_keeps_derived_per_objective_state(conn):
    now = datetime.now(timezone.utc)
    old = _iso(now - timedelta(days=100))
    # Derived state that must survive (FK off: dummy course_run/objective ids).
    # PRAGMA must precede any DML (it's a no-op inside an open transaction).
    await conn.execute("PRAGMA foreign_keys = OFF")
    await _seed_user(conn, 1, "alice")
    await _seed_session(conn, "office_hours:old", 1, old)
    await conn.execute(
        "INSERT INTO learning_evidence_events"
        " (event_uid, user_id, conv_id, status, evidence_kind, evidence_excerpt,"
        "  interpretation, confidence, created_at)"
        " VALUES ('e1', 1, ?, 'shown', 'dialogue', 'ex', 'in', 'high', ?)",
        ("office_hours:old", old),
    )
    await conn.execute(
        "INSERT INTO student_objective_states"
        " (user_id, course_run_id, objective_id, current_status, trend, updated_at)"
        " VALUES (1, 0, 0, 'mastered', 'up', ?)",
        (old,),
    )
    await conn.execute(
        "INSERT INTO manager_student_profiles"
        " (user_id, profile_json, narrative_summary, generated_from_insight_count, updated_at)"
        " VALUES (1, '{}', 'n', 1, ?)",
        (old,),
    )
    await conn.execute(
        "INSERT INTO llm_usage"
        " (user_id, date, model, label, input_tokens, output_tokens,"
        "  cache_read_tokens, cache_creation_tokens)"
        " VALUES (1, '2026-01-01', 'm', 'l', 1, 1, 0, 0)",
    )
    await conn.commit()
    await conn.execute("PRAGMA foreign_keys = ON")

    await purge_expired_conversation_data(conn, retention_days=30)

    for table in (
        "learning_evidence_events",
        "student_objective_states",
        "manager_student_profiles",
        "llm_usage",
    ):
        async with conn.execute(f"SELECT COUNT(*) FROM {table}") as cur:
            (n,) = await cur.fetchone()
        assert n == 1, f"{table} was wrongly purged"


async def test_purge_nulls_issue_report_conv_link(conn):
    """Issue reports survive but their conv_id link is nulled when the session goes."""
    now = datetime.now(timezone.utc)
    old = _iso(now - timedelta(days=100))
    await _seed_user(conn, 1, "alice")
    await _seed_session(conn, "office_hours:old", 1, old)
    await conn.execute(
        "INSERT INTO exercises (id, title, kind, created_at, updated_at)"
        " VALUES (5, 'Ex', 'student', ?, ?)",
        (old, old),
    )
    await conn.execute(
        "INSERT INTO issue_reports (user_id, exercise_id, conv_id, title, created_at)"
        " VALUES (1, 5, ?, 'bug', ?)",
        ("office_hours:old", old),
    )
    await conn.commit()

    await purge_expired_conversation_data(conn, retention_days=30)

    async with conn.execute(
        "SELECT user_id, conv_id FROM issue_reports"
    ) as cur:
        rows = await cur.fetchall()
    assert len(rows) == 1
    assert rows[0][1] is None, "issue_report.conv_id should be nulled, report kept"


async def test_purge_handles_child_session_parent_link(conn):
    """A mentor child session pointing at a purged parent must not break FK."""
    now = datetime.now(timezone.utc)
    old = _iso(now - timedelta(days=100))
    recent = _iso(now - timedelta(days=2))
    await _seed_user(conn, 1, "alice")
    await _seed_session(conn, "office_hours:old", 1, old)
    # Recent child whose parent is the old (to-be-purged) session
    await conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, parent_conv_id, created_at)"
        " VALUES ('mentor:child', 'mentor', 1, 'office_hours:old', ?)",
        (recent,),
    )
    await conn.commit()

    await purge_expired_conversation_data(conn, retention_days=30)

    async with conn.execute(
        "SELECT parent_conv_id FROM sessions WHERE conv_id = 'mentor:child'"
    ) as cur:
        row = await cur.fetchone()
    assert row is not None, "recent child session was wrongly purged"
    assert row[0] is None, "dangling parent_conv_id should be nulled"

    async with conn.execute("PRAGMA foreign_key_check") as cur:
        violations = await cur.fetchall()
    assert violations == []
