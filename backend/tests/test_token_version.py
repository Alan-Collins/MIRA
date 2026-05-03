"""Token version revocation tests (Issue 8)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jose import jwt

from mira.auth.repository import UserRepository
from mira.auth.tokens import ALGORITHM, EXPIRY_HOURS, _secret, create_access_token, decode_access_token
from mira.storage.sqlite import SqliteRepository

TEST_ADMIN_PASSWORD = "StrongAdminPass1"


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    try:
        yield r
    finally:
        await r.close()


@pytest.fixture
async def user_repo(sqlite_repo: SqliteRepository):
    repo = UserRepository(sqlite_repo._conn)
    await repo.initialize(admin_password=TEST_ADMIN_PASSWORD)
    return repo


@pytest.fixture
def client(tmp_path: Path):
    import os
    os.environ["ANTHROPIC_API_KEY"] = "test-key"
    os.environ["MIRA_JWT_SECRET"] = "test-secret-for-testing-purposes-only"
    os.environ["MIRA_ADMIN_PASSWORD"] = TEST_ADMIN_PASSWORD
    os.environ["MIRA_DB_PATH"] = str(tmp_path / "test.sqlite")

    from mira.config import get_settings
    get_settings.cache_clear()

    from mira.server import create_app
    app = create_app()
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c

    get_settings.cache_clear()
    del os.environ["MIRA_DB_PATH"]


def _admin_headers(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _admin_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    return resp.json()["token"]


# ---------------------------------------------------------------------------
# Token version claim and TTL
# ---------------------------------------------------------------------------

async def test_token_version_in_jwt(user_repo: UserRepository):
    user = await user_repo.create_user("alice", "securepass12345", "user")
    token = create_access_token(user)
    payload = jwt.decode(token, _secret(), algorithms=[ALGORITHM])
    assert "tv" in payload
    assert payload["tv"] == user.token_version


def test_2h_ttl():
    assert EXPIRY_HOURS == 2


# ---------------------------------------------------------------------------
# decode_access_token version checking
# ---------------------------------------------------------------------------

async def test_decode_accepts_current_token_version(user_repo: UserRepository):
    user = await user_repo.create_user("bob", "securepass12345", "user")
    token = create_access_token(user)
    result = await decode_access_token(token, user_repo)
    assert result is not None
    assert result.username == "bob"


async def test_decode_rejects_old_token_version(user_repo: UserRepository):
    user = await user_repo.create_user("carol", "securepass12345", "user")
    token = create_access_token(user)
    await user_repo.bump_token_version(user.id)
    result = await decode_access_token(token, user_repo)
    assert result is None


async def test_decode_invalid_token_returns_none(user_repo: UserRepository):
    result = await decode_access_token("not.a.valid.token", user_repo)
    assert result is None


async def test_decode_tampered_token_returns_none(user_repo: UserRepository):
    user = await user_repo.create_user("dave", "securepass12345", "user")
    token = create_access_token(user)
    tampered = token[:-5] + "XXXXX"
    result = await decode_access_token(tampered, user_repo)
    assert result is None


# ---------------------------------------------------------------------------
# Logout endpoint
# ---------------------------------------------------------------------------

def test_logout_invalidates_token(client: TestClient):
    token = _admin_token(client)
    hdrs = {"Authorization": f"Bearer {token}"}

    assert client.get("/auth/me", headers=hdrs).status_code == 200

    resp = client.post("/auth/logout", headers=hdrs)
    assert resp.status_code == 200

    assert client.get("/auth/me", headers=hdrs).status_code == 401


def test_logout_requires_auth(client: TestClient):
    resp = client.post("/auth/logout")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Password change invalidates token
# ---------------------------------------------------------------------------

def test_password_change_invalidates_token(client: TestClient):
    token = _admin_token(client)
    hdrs = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/auth/change-password",
        json={"current_password": TEST_ADMIN_PASSWORD, "new_password": "newpassword123"},
        headers=hdrs,
    )
    assert resp.status_code == 200

    assert client.get("/auth/me", headers=hdrs).status_code == 401


# ---------------------------------------------------------------------------
# Role change invalidates token
# ---------------------------------------------------------------------------

def test_role_change_invalidates_token(client: TestClient):
    mgr_hdrs = _admin_headers(client)

    client.post(
        "/users",
        json={"username": "testuser", "password": "securepass12345", "role": "user"},
        headers=mgr_hdrs,
    )
    user_resp = client.post("/auth/login", json={"username": "testuser", "password": "securepass12345"})
    user_token = user_resp.json()["token"]
    user_hdrs = {"Authorization": f"Bearer {user_token}"}

    assert client.get("/auth/me", headers=user_hdrs).status_code == 200

    users_resp = client.get("/manager/users", headers=mgr_hdrs)
    user_id = next(u["id"] for u in users_resp.json() if u["username"] == "testuser")
    client.patch(f"/manager/users/{user_id}", json={"role": "manager"}, headers=mgr_hdrs)

    assert client.get("/auth/me", headers=user_hdrs).status_code == 401


# ---------------------------------------------------------------------------
# User deletion invalidates token
# ---------------------------------------------------------------------------

def test_user_deletion_invalidates_token(client: TestClient):
    mgr_hdrs = _admin_headers(client)

    client.post(
        "/users",
        json={"username": "todelete", "password": "securepass12345", "role": "user"},
        headers=mgr_hdrs,
    )
    user_resp = client.post("/auth/login", json={"username": "todelete", "password": "securepass12345"})
    user_token = user_resp.json()["token"]
    user_hdrs = {"Authorization": f"Bearer {user_token}"}

    assert client.get("/auth/me", headers=user_hdrs).status_code == 200

    client.delete("/users/todelete", headers=mgr_hdrs)

    assert client.get("/auth/me", headers=user_hdrs).status_code == 401
