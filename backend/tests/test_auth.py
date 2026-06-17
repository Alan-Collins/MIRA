"""Auth module: password hashing, JWT tokens, UserRepository, HTTP endpoints, WS rejection."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from mira.auth.password import hash_password, verify_password
from mira.auth.tokens import create_access_token, decode_access_token
from mira.auth.repository import UserRepository, _DUMMY_HASH
from mira.storage.sqlite import SqliteRepository


# ---------------------------------------------------------------------------
# password
# ---------------------------------------------------------------------------

def test_hash_password_returns_string():
    h = hash_password("secret")
    assert isinstance(h, str)
    assert h != "secret"


def test_verify_password_correct():
    h = hash_password("mypassword")
    assert verify_password("mypassword", h) is True


def test_verify_password_wrong():
    h = hash_password("mypassword")
    assert verify_password("wrong", h) is False


# ---------------------------------------------------------------------------
# tokens
# ---------------------------------------------------------------------------

async def test_create_and_decode_token_roundtrip(user_repo: UserRepository):
    user = await user_repo.create_user("alice", "securepass12345", "user")
    token = create_access_token(user)
    decoded = await decode_access_token(token, user_repo)
    assert decoded is not None
    assert decoded.id == user.id
    assert decoded.username == "alice"
    assert decoded.role == "user"


async def test_decode_invalid_token_returns_none(user_repo: UserRepository):
    assert await decode_access_token("not.a.valid.token", user_repo) is None


async def test_decode_tampered_token_returns_none(user_repo: UserRepository):
    user = await user_repo.create_user("alice2", "securepass12345", "user")
    token = create_access_token(user)
    tampered = token[:-5] + "XXXXX"
    assert await decode_access_token(tampered, user_repo) is None


# ---------------------------------------------------------------------------
# UserRepository
# ---------------------------------------------------------------------------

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
    await repo.initialize(admin_password="StrongAdminPass1")
    return repo


async def test_user_repo_create_and_get(user_repo: UserRepository):
    user = await user_repo.create_user("bob", "securepass12345", "user")
    assert user.username == "bob"
    assert user.role == "user"
    assert user.id is not None

    fetched = await user_repo.get_by_username("bob")
    assert fetched is not None
    assert fetched.username == "bob"


async def test_user_repo_get_missing_returns_none(user_repo: UserRepository):
    result = await user_repo.get_by_username("nobody")
    assert result is None


async def test_user_repo_list_users(user_repo: UserRepository):
    await user_repo.create_user("alice", "securepass12345", "user")
    await user_repo.create_user("charlie", "securepass12345", "manager")
    users = await user_repo.list_users()
    usernames = {u.username for u in users}
    # admin seeded + alice + charlie
    assert "alice" in usernames
    assert "charlie" in usernames


async def test_get_sole_manager_id_returns_lowest_manager(user_repo: UserRepository):
    # The seeded admin (role manager) is the lowest-id manager.
    admin = await user_repo.get_by_username("admin")
    assert admin is not None
    await user_repo.create_user("second_mgr", "securepass12345", "manager")
    assert await user_repo.get_sole_manager_id() == admin.id


async def test_user_repo_update_role(user_repo: UserRepository):
    user = await user_repo.create_user("dave", "securepass12345", "user")
    await user_repo.update_role(user.id, "manager")
    updated = await user_repo.get_by_username("dave")
    assert updated is not None
    assert updated.role == "manager"


async def test_user_repo_seeds_admin_on_initialize(user_repo: UserRepository):
    admin = await user_repo.get_by_username("admin")
    assert admin is not None
    assert admin.role == "manager"


async def test_user_repo_initialize_idempotent(sqlite_repo: SqliteRepository):
    repo = UserRepository(sqlite_repo._conn)
    await repo.initialize(admin_password="StrongAdminPass1")
    await repo.initialize()  # second call without password should not raise or duplicate
    users = await repo.list_users()
    admin_count = sum(1 for u in users if u.username == "admin")
    assert admin_count == 1


async def test_authenticate_nonexistent_user_calls_verify(user_repo: UserRepository):
    with patch("mira.auth.repository.verify_password", return_value=False) as mock_verify:
        result = await user_repo.authenticate("nonexistent", "anypassword")
    assert result is None
    mock_verify.assert_called_once_with("anypassword", _DUMMY_HASH)


async def test_authenticate_nonexistent_user_returns_none(user_repo: UserRepository):
    result = await user_repo.authenticate("nonexistent", "anypassword")
    assert result is None


async def test_authenticate_wrong_password_still_returns_none(user_repo: UserRepository):
    await user_repo.create_user("testuser", "correctpassword123", "user")
    result = await user_repo.authenticate("testuser", "wrongpassword")
    assert result is None


async def test_authenticate_correct_password_returns_user(user_repo: UserRepository):
    await user_repo.create_user("testuser2", "correctpassword123", "user")
    result = await user_repo.authenticate("testuser2", "correctpassword123")
    assert result is not None
    assert result.username == "testuser2"


async def test_user_repo_preferred_name_defaults_none(user_repo: UserRepository):
    user = await user_repo.create_user("carol", "securepass12345", "user")
    assert user.preferred_name is None
    assert await user_repo.get_preferred_name(user.id) is None


async def test_user_repo_update_preferred_name(user_repo: UserRepository):
    user = await user_repo.create_user("dave2", "securepass12345", "user")
    await user_repo.update_preferred_name(user.id, "Dave")
    fetched = await user_repo.get_by_username("dave2")
    assert fetched is not None
    assert fetched.preferred_name == "Dave"
    assert await user_repo.get_preferred_name(user.id) == "Dave"


async def test_user_repo_update_preferred_name_to_none_clears_it(user_repo: UserRepository):
    user = await user_repo.create_user("eve", "securepass12345", "user")
    await user_repo.update_preferred_name(user.id, "Eve")
    await user_repo.update_preferred_name(user.id, None)
    assert await user_repo.get_preferred_name(user.id) is None


async def test_user_repo_mentor_personality_defaults_none(user_repo: UserRepository):
    user = await user_repo.create_user("frank", "securepass12345", "user")
    assert await user_repo.get_mentor_personality(user.id) is None


async def test_user_repo_update_mentor_personality(user_repo: UserRepository):
    user = await user_repo.create_user("grace", "securepass12345", "user")
    await user_repo.update_mentor_personality(user.id, "formal")
    assert await user_repo.get_mentor_personality(user.id) == "formal"


async def test_user_repo_update_mentor_personality_to_none_clears_it(user_repo: UserRepository):
    user = await user_repo.create_user("heidi", "securepass12345", "user")
    await user_repo.update_mentor_personality(user.id, "formal")
    await user_repo.update_mentor_personality(user.id, None)
    assert await user_repo.get_mentor_personality(user.id) is None


# ---------------------------------------------------------------------------
# HTTP endpoints
# ---------------------------------------------------------------------------

TEST_ADMIN_PASSWORD = "StrongAdminPass1"


def test_login_success(client: TestClient):
    resp = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    assert resp.status_code == 200
    data = resp.json()
    assert "token" in data
    assert data["role"] == "manager"


def test_login_wrong_password(client: TestClient):
    resp = client.post("/auth/login", json={"username": "admin", "password": "wrong"})
    assert resp.status_code == 401


def test_login_unknown_user(client: TestClient):
    resp = client.post("/auth/login", json={"username": "ghost", "password": "pw"})
    assert resp.status_code == 401


def test_auth_me_valid_token(client: TestClient):
    login = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    token = login.json()["token"]
    resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["username"] == "admin"
    assert data["role"] == "manager"
    assert "preferred_name" in data


def test_patch_me_sets_preferred_name(client: TestClient):
    login = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    token = login.json()["token"]
    resp = client.patch(
        "/auth/me",
        json={"preferred_name": "Admin McAdmin"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["preferred_name"] == "Admin McAdmin"


def test_patch_me_empty_string_clears_preferred_name(client: TestClient):
    login = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    token = login.json()["token"]
    client.patch("/auth/me", json={"preferred_name": "Al"}, headers={"Authorization": f"Bearer {token}"})
    resp = client.patch("/auth/me", json={"preferred_name": ""}, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["preferred_name"] is None


def test_get_me_reflects_updated_preferred_name(client: TestClient):
    login = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    token = login.json()["token"]
    client.patch("/auth/me", json={"preferred_name": "Al"}, headers={"Authorization": f"Bearer {token}"})
    resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.json()["preferred_name"] == "Al"


def test_auth_me_includes_mentor_personality(client: TestClient):
    login = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    token = login.json()["token"]
    resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert "mentor_personality" in resp.json()


def test_patch_me_sets_mentor_personality(client: TestClient):
    login = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    token = login.json()["token"]
    resp = client.patch(
        "/auth/me",
        json={"mentor_personality": "formal"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["mentor_personality"] == "formal"


def test_patch_me_rejects_unknown_mentor_personality(client: TestClient):
    login = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    token = login.json()["token"]
    resp = client.patch(
        "/auth/me",
        json={"mentor_personality": "nonsense"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_auth_me_missing_token(client: TestClient):
    resp = client.get("/auth/me")
    assert resp.status_code == 401


def test_auth_me_invalid_token(client: TestClient):
    resp = client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# WebSocket: ticket-based auth (Issue 14)
# ---------------------------------------------------------------------------

def test_websocket_rejected_without_ticket(client: TestClient):
    with pytest.raises(Exception):
        with client.websocket_connect("/ws", headers={"Origin": "http://localhost:5173"}):
            pass


def test_websocket_rejected_with_invalid_ticket(client: TestClient):
    with pytest.raises(Exception):
        with client.websocket_connect("/ws?ticket=invalid", headers={"Origin": "http://localhost:5173"}):
            pass


def test_websocket_accepted_with_valid_ticket(client: TestClient):
    login = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    token = login.json()["token"]
    ticket = client.post("/auth/ws-ticket", headers={"Authorization": f"Bearer {token}"}).json()["ticket"]
    # Should connect without raising (we close immediately after)
    with client.websocket_connect(f"/ws?ticket={ticket}", headers={"Origin": "http://localhost:5173"}):
        pass  # connected successfully
