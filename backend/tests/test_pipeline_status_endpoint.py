"""Tests for GET /auth/me/pipeline-status endpoint."""

from __future__ import annotations

import os

from fastapi.testclient import TestClient


def _create_user_and_login(client: TestClient, username: str = "testuser") -> dict:
    admin_token = client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    ).json()["token"]
    client.post(
        "/users",
        json={"username": username, "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    token = client.post(
        "/auth/login", json={"username": username, "password": "securepass12345"}
    ).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_pipeline_status_requires_auth(client: TestClient) -> None:
    resp = client.get("/auth/me/pipeline-status")
    assert resp.status_code == 401


def test_pipeline_status_returns_false_when_no_running_pipeline(client: TestClient) -> None:
    headers = _create_user_and_login(client)
    resp = client.get("/auth/me/pipeline-status", headers=headers)
    assert resp.status_code == 200
    assert resp.json() == {"is_running": False, "awaiting_summary": 0}


def test_pipeline_status_returns_true_when_pipeline_running(client: TestClient) -> None:
    headers = _create_user_and_login(client)

    # Directly insert a session with pipeline_status='running' for the user
    import aiosqlite
    import asyncio
    db_path = os.environ["MIRA_DB_PATH"]

    async def _set_running():
        async with aiosqlite.connect(db_path) as db:
            async with db.execute("SELECT id FROM users WHERE username = 'testuser'") as cur:
                uid = (await cur.fetchone())[0]
            await db.execute(
                "INSERT INTO sessions (conv_id, kind, user_id, created_at, pipeline_status)"
                " VALUES ('pair-test', 'pair_coder', ?, '2024-01-01', 'running')",
                (uid,),
            )
            await db.commit()

    asyncio.run(_set_running())

    resp = client.get("/auth/me/pipeline-status", headers=headers)
    assert resp.status_code == 200
    assert resp.json() == {"is_running": True, "awaiting_summary": 0}


def test_pipeline_status_counts_sessions_queued_for_a_deferred_summary(
    client: TestClient,
) -> None:
    """A queued session must warn, not block: its batch window runs to hours."""
    headers = _create_user_and_login(client, username="queueduser")

    import aiosqlite
    import asyncio
    db_path = os.environ["MIRA_DB_PATH"]

    async def _set_queued():
        async with aiosqlite.connect(db_path) as db:
            async with db.execute(
                "SELECT id FROM users WHERE username = 'queueduser'"
            ) as cur:
                uid = (await cur.fetchone())[0]
            for conv_id in ("office_hours-q1", "office_hours-q2"):
                await db.execute(
                    "INSERT INTO sessions (conv_id, kind, user_id, created_at, pipeline_status)"
                    " VALUES (?, 'student', ?, '2024-01-01', 'queued')",
                    (conv_id, uid),
                )
            await db.commit()

    asyncio.run(_set_queued())

    body = client.get("/auth/me/pipeline-status", headers=headers).json()
    assert body["awaiting_summary"] == 2
    # Queued work is not "running" — the mentor stays available.
    assert body["is_running"] is False
