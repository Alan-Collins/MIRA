"""Tests for GET /auth/me/pipeline-status endpoint."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path: Path):
    os.environ["ANTHROPIC_API_KEY"] = "test-key"
    os.environ["MIRA_JWT_SECRET"] = "test-secret-for-testing-purposes-only"
    os.environ["MIRA_ADMIN_PASSWORD"] = "StrongAdminPass1"
    os.environ["MIRA_DB_PATH"] = str(tmp_path / "test.sqlite")

    from mira.config import get_settings
    get_settings.cache_clear()

    from mira.server import create_app
    app = create_app()
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c

    get_settings.cache_clear()
    del os.environ["MIRA_DB_PATH"]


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
    assert resp.json() == {"is_running": False}


def test_pipeline_status_returns_true_when_pipeline_running(client: TestClient) -> None:
    headers = _create_user_and_login(client)

    # Directly insert a session with pipeline_status='running' for the user
    import aiosqlite
    import asyncio
    db_path = os.environ["MIRA_DB_PATH"]

    async def _set_running():
        async with aiosqlite.connect(db_path) as db:
            await db.execute(
                "INSERT INTO sessions (conv_id, kind, user_id, created_at, pipeline_status)"
                " VALUES ('pair-test', 'pair_coder', 'testuser', '2024-01-01', 'running')"
            )
            await db.commit()

    asyncio.run(_set_running())

    resp = client.get("/auth/me/pipeline-status", headers=headers)
    assert resp.status_code == 200
    assert resp.json() == {"is_running": True}
