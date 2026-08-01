"""GET /auth/me/pending-summaries — the student's list of unsummarised sessions.

Feeds the sidebar "awaiting summary" modal. A student can open each entry
read-only, so the list must identify a session the way the student recognises it
(exercise title first) rather than by its internal conv_id.
"""

from __future__ import annotations

import asyncio
import os

from fastapi.testclient import TestClient


def _login(client: TestClient, username: str = "pendinguser") -> dict:
    admin = client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    ).json()["token"]
    client.post(
        "/users",
        json={"username": username, "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {admin}"},
    )
    token = client.post(
        "/auth/login", json={"username": username, "password": "securepass12345"}
    ).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _seed(client: TestClient, username: str, rows: list[tuple]) -> None:
    """rows: (conv_id, kind, pipeline_status, created_at, message_ts)."""
    import aiosqlite

    db_path = os.environ["MIRA_DB_PATH"]

    async def _go():
        async with aiosqlite.connect(db_path) as db:
            async with db.execute(
                "SELECT id FROM users WHERE username = ?", (username,)
            ) as cur:
                uid = (await cur.fetchone())[0]
            for conv_id, kind, status, created_at, ts in rows:
                await db.execute(
                    "INSERT INTO sessions (conv_id, kind, user_id, created_at, pipeline_status)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (conv_id, kind, uid, created_at, status),
                )
                await db.execute(
                    "INSERT INTO messages (conv_id, role, content, ts) VALUES (?, 'user', 'hi', ?)",
                    (conv_id, ts),
                )
            await db.commit()

    asyncio.run(_go())


def test_requires_auth(client: TestClient):
    assert client.get("/auth/me/pending-summaries").status_code == 401


def test_empty_when_nothing_is_queued(client: TestClient):
    headers = _login(client, "emptypending")
    assert client.get("/auth/me/pending-summaries", headers=headers).json() == []


def test_lists_only_queued_sessions(client: TestClient):
    headers = _login(client, "queuedonly")
    _seed(client, "queuedonly", [
        ("office_hours-p1", "student", "queued", "2026-08-01T10:00:00", "2026-08-01T11:05:00"),
        ("office_hours-p2", "student", "complete", "2026-08-01T09:00:00", "2026-08-01T09:30:00"),
        ("pair-p3", "pair_coder", None, "2026-08-01T08:00:00", "2026-08-01T08:30:00"),
    ])
    body = client.get("/auth/me/pending-summaries", headers=headers).json()
    assert [item["conv_id"] for item in body] == ["office_hours-p1"]


def test_ordered_newest_first(client: TestClient):
    headers = _login(client, "ordered")
    _seed(client, "ordered", [
        ("office_hours-old", "student", "queued", "2026-07-30T10:00:00", "2026-07-30T10:30:00"),
        ("office_hours-new", "student", "queued", "2026-08-01T10:00:00", "2026-08-01T10:30:00"),
        ("broken-code-mid", "broken_code", "queued", "2026-07-31T10:00:00", "2026-07-31T10:30:00"),
    ])
    body = client.get("/auth/me/pending-summaries", headers=headers).json()
    assert [item["conv_id"] for item in body] == [
        "office_hours-new", "broken-code-mid", "office_hours-old",
    ]


def test_entry_carries_what_the_row_renders(client: TestClient):
    headers = _login(client, "fields")
    _seed(client, "fields", [
        ("office_hours-f1", "student", "queued", "2026-08-01T10:00:00", "2026-08-01T11:05:00"),
    ])
    item = client.get("/auth/me/pending-summaries", headers=headers).json()[0]
    assert item["kind"] == "student"
    # ended_at is the last message, not session creation — that is when the
    # student actually stopped working.
    assert item["ended_at"] == "2026-08-01T11:05:00"
    assert "exercise_title" in item
    assert item["conv_id"] == "office_hours-f1"


def test_does_not_leak_another_students_sessions(client: TestClient):
    _login(client, "owner")
    _seed(client, "owner", [
        ("office_hours-owned", "student", "queued", "2026-08-01T10:00:00", "2026-08-01T10:30:00"),
    ])
    other = _login(client, "other")
    body = client.get("/auth/me/pending-summaries", headers=other).json()
    assert body == []


def test_excludes_mentor_popups(client: TestClient):
    """Popups are summarised as part of their parent; a student never opened one
    as a session in its own right, so listing it would be noise."""
    headers = _login(client, "popups")
    _seed(client, "popups", [
        ("mentor-pop1", "mentor", "queued", "2026-08-01T10:00:00", "2026-08-01T10:30:00"),
        ("office_hours-parent", "student", "queued", "2026-08-01T10:00:00", "2026-08-01T10:30:00"),
    ])
    body = client.get("/auth/me/pending-summaries", headers=headers).json()
    assert [item["conv_id"] for item in body] == ["office_hours-parent"]
