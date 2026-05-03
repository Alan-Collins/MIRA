"""Stats endpoints: GET /manager/stats/summary, GET /manager/stats/user/{user_id}."""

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


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _user_token(client: TestClient) -> str:
    mgr_token = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}).json()["token"]
    client.post("/users", json={"username": "regular", "password": "securepass12345", "role": "user"}, headers={"Authorization": f"Bearer {mgr_token}"})
    return client.post("/auth/login", json={"username": "regular", "password": "securepass12345"}).json()["token"]


def _seed_data(client: TestClient, token: str) -> dict:
    """Create a user, seed sessions and messages directly via DB."""
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo

    import asyncio

    async def _setup():
        user = await user_repo.create_user("alice", "securepass12345", "user")
        await repo.ensure_session("student-conv-1", kind="student", user_id=str(user.id))
        await repo.append_message("student-conv-1", "user", "hello")
        await repo.append_message("student-conv-1", "assistant", "hi there")
        await repo.ensure_session("student-conv-2", kind="student", user_id=str(user.id))
        await repo.append_message("student-conv-2", "user", "another message")
        await repo.ensure_session("pair-conv-1", kind="pair_coder", user_id=str(user.id))
        await repo.append_message("pair-conv-1", "user", "let us code")
        return user

    loop = asyncio.new_event_loop()
    user = loop.run_until_complete(_setup())
    loop.close()
    return {"user_id": user.id}


# ---------------------------------------------------------------------------
# GET /manager/stats/summary
# ---------------------------------------------------------------------------

def test_summary_requires_auth(client: TestClient):
    resp = client.get("/manager/stats/summary")
    assert resp.status_code == 401


def test_summary_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_summary_empty_database(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert "by_kind" in data
    assert "by_user" in data


def test_summary_returns_correct_aggregates(client: TestClient):
    token = _manager_token(client)
    ids = _seed_data(client, token)

    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    # by_kind: student sessions and pair_coder sessions
    by_kind = {row["kind"]: row for row in data["by_kind"]}
    assert "student" in by_kind
    assert by_kind["student"]["session_count"] == 2
    assert by_kind["student"]["message_count"] == 3  # 2 + 1
    assert "pair_coder" in by_kind
    assert by_kind["pair_coder"]["session_count"] == 1
    assert by_kind["pair_coder"]["message_count"] == 1

    # by_user: alice should appear
    by_user = {row["user_id"]: row for row in data["by_user"]}
    assert str(ids["user_id"]) in by_user
    alice = by_user[str(ids["user_id"])]
    assert alice["total_sessions"] == 3
    assert alice["total_messages"] == 4  # 2 + 1 + 1


# ---------------------------------------------------------------------------
# GET /manager/stats/user/{user_id}
# ---------------------------------------------------------------------------

def test_user_detail_requires_auth(client: TestClient):
    resp = client.get("/manager/stats/user/1")
    assert resp.status_code == 401


def test_user_detail_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/stats/user/1", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_user_detail_not_found(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/stats/user/9999", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 404


def test_user_detail_returns_correct_data(client: TestClient):
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    resp = client.get(f"/manager/stats/user/{user_id}", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["user_id"] == str(user_id)
    assert data["total_sessions"] == 3
    assert data["total_messages"] == 4
    assert "first_active" in data
    assert "last_active" in data
    assert "sessions" in data
    assert len(data["sessions"]) == 3

    # Each session entry has conv_id, kind, message_count
    session_map = {s["conv_id"]: s for s in data["sessions"]}
    assert "student-conv-1" in session_map
    assert session_map["student-conv-1"]["message_count"] == 2
    assert session_map["student-conv-1"]["kind"] == "student"
    assert "pair-conv-1" in session_map
    assert session_map["pair-conv-1"]["message_count"] == 1
