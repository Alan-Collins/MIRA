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
    assert alice["input_tokens"] == 0
    assert alice["output_tokens"] == 0
    assert alice["cache_read_tokens"] == 0
    assert alice["cache_creation_tokens"] == 0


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


def test_summary_includes_token_counts(client: TestClient):
    """by_user rows include non-zero token counts when llm_usage is seeded."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    # Seed llm_usage directly
    repo = client.app.state.repo
    import asyncio

    async def _seed_usage():
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-01", "claude-test", 1000, 400, 200, 50),
        )
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-02", "claude-test", 500, 100, 0, 0),
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    by_user = {row["user_id"]: row for row in data["by_user"]}
    alice = by_user[str(user_id)]
    assert alice["input_tokens"] == 1500
    assert alice["output_tokens"] == 500
    assert alice["cache_read_tokens"] == 200
    assert alice["cache_creation_tokens"] == 50


# ---------------------------------------------------------------------------
# GET /manager/stats/hourly-active
# ---------------------------------------------------------------------------

def test_hourly_active_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/stats/hourly-active", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_hourly_active_returns_24_bins(client: TestClient):
    token = _manager_token(client)
    repo = client.app.state.repo

    import asyncio

    async def _setup():
        await repo._conn.execute(
            "INSERT INTO users (id, username, hashed_password, role, created_at) VALUES (99, 'tester', 'x', 'user', '2025-01-01T00:00:00')"
        )
        await repo._conn.execute(
            "INSERT INTO sessions (conv_id, user_id, kind, created_at) VALUES ('test-conv', '99', 'student', '2025-01-01T00:00:00')"
        )
        await repo._conn.execute(
            "INSERT INTO messages (conv_id, role, content, ts) VALUES ('test-conv', 'user', 'hi', '2025-01-15T10:00:00')"
        )
        await repo._conn.execute(
            "INSERT INTO messages (conv_id, role, content, ts) VALUES ('test-conv', 'user', 'hey', '2025-01-15T10:30:00')"
        )
        await repo._conn.execute(
            "INSERT INTO messages (conv_id, role, content, ts) VALUES ('test-conv', 'user', 'yo', '2025-01-16T14:30:00')"
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()

    resp = client.get("/manager/stats/hourly-active", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    assert len(data) == 24
    hours = {d["hour"]: d["unique_users"] for d in data}
    assert hours[10] == 1
    assert hours[14] == 1
    for h in range(24):
        if h not in (10, 14):
            assert hours[h] == 0


def test_hourly_active_empty_database(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/stats/hourly-active", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 24
    assert all(d["unique_users"] == 0 for d in data)


def test_user_token_detail_returns_per_model(client: TestClient):
    """GET /manager/stats/user/{user_id}/tokens returns per-model token breakdown."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    repo = client.app.state.repo
    import asyncio

    async def _seed_usage():
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-01", "claude-sonnet-4", 800, 300, 100, 25),
        )
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-01", "claude-haiku-4", 200, 50, 0, 0),
        )
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-02", "claude-sonnet-4", 400, 100, 50, 10),
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get(
        f"/manager/stats/user/{user_id}/tokens",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    by_model = {row["model"]: row for row in data}
    assert "claude-sonnet-4" in by_model
    assert "claude-haiku-4" in by_model

    sonnet = by_model["claude-sonnet-4"]
    assert sonnet["input_tokens"] == 1200  # 800 + 400
    assert sonnet["output_tokens"] == 400   # 300 + 100
    assert sonnet["cache_read_tokens"] == 150   # 100 + 50
    assert sonnet["cache_creation_tokens"] == 35  # 25 + 10

    haiku = by_model["claude-haiku-4"]
    assert haiku["input_tokens"] == 200
    assert haiku["output_tokens"] == 50
    assert haiku["cache_read_tokens"] == 0
    assert haiku["cache_creation_tokens"] == 0
