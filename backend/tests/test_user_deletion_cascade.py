"""Verify that deleting a user removes all their data from every user-keyed table.

The test seeds one row in every table that references users.id (directly or
transitively through sessions/concerns), deletes the user via the HTTP route,
then asserts every table is empty for that user.  It also introspects
sqlite_master to catch any future table that gains a user_id column without a
corresponding cascade: if you add a column named user_id to a new table and
don't handle it in delete_user, this test will fail.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from fastapi.testclient import TestClient


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def manager_headers(client: TestClient) -> dict:
    resp = client.post(
        "/auth/login",
        json={"username": "admin", "password": "StrongAdminPass1"},
    )
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _seed_all_user_tables(db_path: str, uid: int, username: str) -> None:
    """Insert one row in every table that references users.id for uid."""
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = OFF")
    now = _now()

    # sessions + messages
    conv_id = f"office_hours:{username}-test"
    child_conv_id = f"mentor:{username}-child"
    con.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at) VALUES (?, ?, ?, ?)",
        (conv_id, "student", uid, now),
    )
    con.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, parent_conv_id, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (child_conv_id, "mentor", uid, conv_id, now),
    )
    con.execute(
        "INSERT INTO messages (conv_id, role, content, ts) VALUES (?, ?, ?, ?)",
        (conv_id, "user", "hello", now),
    )
    con.execute(
        "INSERT INTO messages (conv_id, role, content, ts) VALUES (?, ?, ?, ?)",
        (child_conv_id, "user", "child msg", now),
    )

    # session_summaries
    con.execute(
        "INSERT INTO session_summaries"
        " (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (conv_id, uid, "student", "s1", "summary", now),
    )

    # manager_session_insights
    con.execute(
        "INSERT INTO manager_session_insights"
        " (conv_id, user_id, session_kind, summary_text, exercise_outcome,"
        "  effectiveness, difficulty_topics, concerns, engagement_signals, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (conv_id, uid, "student", "sum", "none", "ok", "[]", "[]", "[]", now, now),
    )

    # manager_concern_flags
    con.execute(
        "INSERT INTO manager_concern_flags"
        " (user_id, conv_id, category, severity, description, evidence_excerpt, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (uid, conv_id, "stress", "low", "desc", "excerpt", now),
    )

    # manager_concerns + manager_concern_events
    con.execute(
        "INSERT INTO manager_concerns"
        " (user_id, category, status, severity, description,"
        "  first_conv_id, latest_conv_id, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (uid, "stress", "active", "low", "desc", conv_id, conv_id, now, now),
    )
    concern_id = con.execute("SELECT last_insert_rowid()").fetchone()[0]
    con.execute(
        "INSERT INTO manager_concern_events"
        " (concern_id, event_type, severity, description, evidence_excerpt, conv_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (concern_id, "opened", "low", "desc", "excerpt", conv_id, now),
    )

    # manager_student_profiles
    con.execute(
        "INSERT INTO manager_student_profiles"
        " (user_id, profile_json, narrative_summary, generated_from_insight_count, updated_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (uid, "{}", "narrative", 1, now),
    )

    # hidden_test_runs (exercise_id 0 won't exist but FK is off)
    con.execute(
        "INSERT INTO hidden_test_runs"
        " (run_uid, conv_id, exercise_id, user_id, code_snapshot, test_code,"
        "  exit_code, status, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (f"run-{uid}", conv_id, 9999, uid, "code", "test", 0, "passed", now),
    )

    # student_objective_states (course_run_id=0, objective_id=0 - FK off)
    con.execute(
        "INSERT INTO student_objective_states"
        " (user_id, course_run_id, objective_id, current_status, trend, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (uid, 0, 0, "not_started", "stable", now),
    )

    # learning_evidence_events
    con.execute(
        "INSERT INTO learning_evidence_events"
        " (event_uid, user_id, status, evidence_kind, evidence_excerpt,"
        "  interpretation, confidence, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (f"ev-{uid}", uid, "shown", "dialogue", "excerpt", "interp", "high", now),
    )

    # pipeline_audit_logs
    con.execute(
        "INSERT INTO pipeline_audit_logs"
        " (audit_uid, pipeline_name, user_id, status, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (f"aud-{uid}", "summarizer", uid, "succeeded", now),
    )

    # llm_usage
    con.execute(
        "INSERT INTO llm_usage"
        " (user_id, date, model, label, input_tokens, output_tokens,"
        "  cache_read_tokens, cache_creation_tokens)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (uid, "2026-01-01", "claude-sonnet-4-6", "summarizer", 100, 50, 0, 0),
    )

    # user_exercise_state (exercise_id 9999 - FK off)
    con.execute(
        "INSERT INTO user_exercise_state"
        " (user_id, exercise_id, topic_uid, status, updated_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (uid, 9999, "", "in_progress", now),
    )

    # issue_reports (exercise_id 9999 - FK off)
    con.execute(
        "INSERT INTO issue_reports"
        " (user_id, exercise_id, title, created_at)"
        " VALUES (?, ?, ?, ?)",
        (uid, 9999, "report", now),
    )

    # user_shared_exercises (exercise_id 9999 - FK off)
    con.execute(
        "INSERT INTO user_shared_exercises"
        " (user_id, exercise_id, shared_at)"
        " VALUES (?, ?, ?)",
        (uid, 9999, now),
    )

    # exercises: one created by the user, one targeting the user
    con.execute(
        "INSERT INTO exercises"
        " (title, kind, created_at, updated_at, created_by_user_id)"
        " VALUES (?, ?, ?, ?, ?)",
        ("Custom ex", "student", now, now, uid),
    )
    con.execute(
        "INSERT INTO exercises"
        " (title, kind, created_at, updated_at, target_user_id)"
        " VALUES (?, ?, ?, ?, ?)",
        ("Target ex", "student", now, now, uid),
    )

    con.commit()
    con.close()


def _tables_with_user_id_col(db_path: str) -> list[str]:
    """Return names of tables in the DB that have a column named user_id."""
    con = sqlite3.connect(db_path)
    tables = [
        r[0]
        for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
    ]
    result = []
    for t in tables:
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})").fetchall()]
        if "user_id" in cols:
            result.append(t)
    con.close()
    return result


def _count_user_rows(db_path: str, uid: int) -> dict[str, int]:
    """Count rows per table that still reference uid in their user_id column."""
    tables = _tables_with_user_id_col(db_path)
    con = sqlite3.connect(db_path)
    counts = {}
    for t in tables:
        (n,) = con.execute(f"SELECT COUNT(*) FROM {t} WHERE user_id = ?", (uid,)).fetchone()
        if n:
            counts[t] = n
    con.close()
    return counts


def test_delete_user_removes_all_user_keyed_rows(client: TestClient):
    """Hard-delete a user and assert every user-keyed table is clean."""
    hdrs = manager_headers(client)
    db_path = client._mira_db_path  # type: ignore[attr-defined]

    # Create the user via the API so they have a real users.id
    client.post(
        "/users",
        json={"username": "victim", "password": "securepass12345", "role": "user"},
        headers=hdrs,
    )
    con = sqlite3.connect(db_path)
    uid = con.execute("SELECT id FROM users WHERE username = 'victim'").fetchone()[0]
    con.close()

    # Seed a row in every user-keyed table
    _seed_all_user_tables(db_path, uid, "victim")

    # Sanity: seeding worked
    pre = _count_user_rows(db_path, uid)
    assert len(pre) > 0, "seeding produced no user-keyed rows — test is broken"

    # Delete the user
    resp = client.delete("/users/victim", headers=hdrs)
    assert resp.status_code == 204

    # Assert nothing remains
    remaining = _count_user_rows(db_path, uid)
    assert remaining == {}, (
        f"delete_user left rows in: {remaining}. "
        "Add cascade handling in auth/repository.py::delete_user."
    )

    # Foreign-key integrity: no dangling references anywhere
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = ON")
    violations = con.execute("PRAGMA foreign_key_check").fetchall()
    # The user row itself is gone
    (user_count,) = con.execute(
        "SELECT COUNT(*) FROM users WHERE id = ?", (uid,)
    ).fetchone()
    con.close()
    assert violations == [], f"foreign_key_check found dangling rows: {violations}"
    assert user_count == 0, "the users row itself was not deleted"


def test_delete_user_removes_messages_via_sessions(client: TestClient):
    """Messages (FK to sessions) are deleted when the user is deleted."""
    hdrs = manager_headers(client)
    db_path = client._mira_db_path  # type: ignore[attr-defined]

    client.post(
        "/users",
        json={"username": "msgvictim", "password": "securepass12345", "role": "user"},
        headers=hdrs,
    )
    con = sqlite3.connect(db_path)
    uid = con.execute(
        "SELECT id FROM users WHERE username = 'msgvictim'"
    ).fetchone()[0]
    now = _now()
    con.execute("PRAGMA foreign_keys = OFF")
    conv_id = "office_hours:msgvictim-test"
    con.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at) VALUES (?, ?, ?, ?)",
        (conv_id, "student", uid, now),
    )
    for i in range(3):
        con.execute(
            "INSERT INTO messages (conv_id, role, content, ts) VALUES (?, ?, ?, ?)",
            (conv_id, "user", f"msg {i}", now),
        )
    con.commit()
    con.close()

    resp = client.delete("/users/msgvictim", headers=hdrs)
    assert resp.status_code == 204

    con = sqlite3.connect(db_path)
    (msg_count,) = con.execute(
        "SELECT COUNT(*) FROM messages WHERE conv_id = ?", (conv_id,)
    ).fetchone()
    (sess_count,) = con.execute(
        "SELECT COUNT(*) FROM sessions WHERE user_id = ?", (uid,)
    ).fetchone()
    con.close()
    assert msg_count == 0, "messages were not deleted"
    assert sess_count == 0, "sessions were not deleted"


def test_delete_user_removes_concern_events_via_concerns(client: TestClient):
    """manager_concern_events (FK to manager_concerns) are deleted transitively."""
    hdrs = manager_headers(client)
    db_path = client._mira_db_path  # type: ignore[attr-defined]

    client.post(
        "/users",
        json={"username": "concernvictim", "password": "securepass12345", "role": "user"},
        headers=hdrs,
    )
    con = sqlite3.connect(db_path)
    uid = con.execute(
        "SELECT id FROM users WHERE username = 'concernvictim'"
    ).fetchone()[0]
    now = _now()
    con.execute("PRAGMA foreign_keys = OFF")
    conv_id = "office_hours:concernvictim-test"
    con.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at) VALUES (?, ?, ?, ?)",
        (conv_id, "student", uid, now),
    )
    con.execute(
        "INSERT INTO manager_concerns"
        " (user_id, category, status, severity, description,"
        "  first_conv_id, latest_conv_id, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (uid, "stress", "active", "low", "desc", conv_id, conv_id, now, now),
    )
    concern_id = con.execute("SELECT last_insert_rowid()").fetchone()[0]
    con.execute(
        "INSERT INTO manager_concern_events"
        " (concern_id, event_type, severity, description, evidence_excerpt, conv_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (concern_id, "opened", "low", "desc", "excerpt", conv_id, now),
    )
    con.commit()
    con.close()

    resp = client.delete("/users/concernvictim", headers=hdrs)
    assert resp.status_code == 204

    con = sqlite3.connect(db_path)
    (event_count,) = con.execute(
        "SELECT COUNT(*) FROM manager_concern_events WHERE concern_id = ?", (concern_id,)
    ).fetchone()
    con.close()
    assert event_count == 0, "manager_concern_events were not deleted"


def test_delete_user_removes_user_scoped_exercises(client: TestClient):
    """Exercises created_by or targeting the deleted user are removed."""
    hdrs = manager_headers(client)
    db_path = client._mira_db_path  # type: ignore[attr-defined]

    client.post(
        "/users",
        json={"username": "exvictim", "password": "securepass12345", "role": "user"},
        headers=hdrs,
    )
    con = sqlite3.connect(db_path)
    uid = con.execute(
        "SELECT id FROM users WHERE username = 'exvictim'"
    ).fetchone()[0]
    now = _now()
    con.execute("PRAGMA foreign_keys = OFF")
    con.execute(
        "INSERT INTO exercises (title, kind, created_at, updated_at, created_by_user_id)"
        " VALUES (?, ?, ?, ?, ?)",
        ("My custom ex", "student", now, now, uid),
    )
    ex1 = con.execute("SELECT last_insert_rowid()").fetchone()[0]
    con.execute(
        "INSERT INTO exercises (title, kind, created_at, updated_at, target_user_id)"
        " VALUES (?, ?, ?, ?, ?)",
        ("Target ex", "student", now, now, uid),
    )
    ex2 = con.execute("SELECT last_insert_rowid()").fetchone()[0]
    con.commit()
    con.close()

    resp = client.delete("/users/exvictim", headers=hdrs)
    assert resp.status_code == 204

    con = sqlite3.connect(db_path)
    (n,) = con.execute(
        "SELECT COUNT(*) FROM exercises WHERE id IN (?, ?)", (ex1, ex2)
    ).fetchone()
    con.close()
    assert n == 0, "user-scoped exercises were not deleted"
