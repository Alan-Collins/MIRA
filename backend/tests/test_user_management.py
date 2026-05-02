"""User management endpoints: GET /users, POST /users, DELETE /users/{username}."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path: Path):
    import os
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


def manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def manager_headers(client: TestClient) -> dict:
    return {"Authorization": f"Bearer {manager_token(client)}"}


def create_user_headers(client: TestClient) -> dict:
    """Create a regular user and return auth headers for that user."""
    client.post(
        "/users",
        json={"username": "testuser", "password": "securepass12345", "role": "user"},
        headers=manager_headers(client),
    )
    resp = client.post("/auth/login", json={"username": "testuser", "password": "securepass12345"})
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# GET /users
# ---------------------------------------------------------------------------

def test_list_users_returns_all_users(client: TestClient):
    hdrs = manager_headers(client)
    # create a couple of users
    client.post("/users", json={"username": "alice", "password": "securepass12345", "role": "user"}, headers=hdrs)
    client.post("/users", json={"username": "bob", "password": "securepass12345", "role": "manager"}, headers=hdrs)

    resp = client.get("/users", headers=hdrs)
    assert resp.status_code == 200
    data = resp.json()
    usernames = {u["username"] for u in data}
    assert "alice" in usernames
    assert "bob" in usernames
    assert "admin" in usernames


def test_list_users_no_password_field(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.get("/users", headers=hdrs)
    assert resp.status_code == 200
    for user in resp.json():
        assert "password" not in user
        assert "hashed_password" not in user


def test_list_users_has_required_fields(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.get("/users", headers=hdrs)
    assert resp.status_code == 200
    for user in resp.json():
        assert "username" in user
        assert "role" in user
        assert "created_at" in user


def test_list_users_requires_manager_role(client: TestClient):
    hdrs = create_user_headers(client)
    resp = client.get("/users", headers=hdrs)
    assert resp.status_code == 403


def test_list_users_requires_auth(client: TestClient):
    resp = client.get("/users")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# POST /users
# ---------------------------------------------------------------------------

def test_create_user_success(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.post(
        "/users",
        json={"username": "newuser", "password": "securepass12345", "role": "user"},
        headers=hdrs,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["username"] == "newuser"
    assert data["role"] == "user"
    assert "created_at" in data
    assert "password" not in data
    assert "hashed_password" not in data


def test_create_user_default_role_is_user(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.post(
        "/users",
        json={"username": "noroler", "password": "securepass12345"},
        headers=hdrs,
    )
    assert resp.status_code == 201
    assert resp.json()["role"] == "user"


def test_create_user_can_set_manager_role(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.post(
        "/users",
        json={"username": "mgr2", "password": "securepass12345", "role": "manager"},
        headers=hdrs,
    )
    assert resp.status_code == 201
    assert resp.json()["role"] == "manager"


def test_create_user_duplicate_returns_409(client: TestClient):
    hdrs = manager_headers(client)
    client.post("/users", json={"username": "dupuser", "password": "securepass12345"}, headers=hdrs)
    resp = client.post("/users", json={"username": "dupuser", "password": "securepass12345"}, headers=hdrs)
    assert resp.status_code == 409
    assert "already taken" in resp.json()["detail"]


def test_create_user_short_username_returns_422(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.post(
        "/users",
        json={"username": "ab", "password": "securepass12345"},
        headers=hdrs,
    )
    assert resp.status_code == 422


def test_create_user_short_password_returns_422(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.post(
        "/users",
        json={"username": "validuser", "password": "short"},
        headers=hdrs,
    )
    assert resp.status_code == 422


def test_create_user_invalid_username_chars_returns_422(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.post(
        "/users",
        json={"username": "bad user!", "password": "securepass12345"},
        headers=hdrs,
    )
    assert resp.status_code == 422


def test_create_user_invalid_role_returns_422(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.post(
        "/users",
        json={"username": "validuser", "password": "securepass12345", "role": "admin"},
        headers=hdrs,
    )
    assert resp.status_code == 422


def test_create_user_requires_manager_role(client: TestClient):
    hdrs = create_user_headers(client)
    resp = client.post(
        "/users",
        json={"username": "anothernew", "password": "securepass12345"},
        headers=hdrs,
    )
    assert resp.status_code == 403


def test_create_user_requires_auth(client: TestClient):
    resp = client.post("/users", json={"username": "noauth", "password": "securepass12345"})
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# DELETE /users/{username}
# ---------------------------------------------------------------------------

def test_delete_user_success(client: TestClient):
    hdrs = manager_headers(client)
    client.post("/users", json={"username": "todelete", "password": "securepass12345"}, headers=hdrs)
    resp = client.delete("/users/todelete", headers=hdrs)
    assert resp.status_code == 204


def test_delete_user_removes_from_list(client: TestClient):
    hdrs = manager_headers(client)
    client.post("/users", json={"username": "removeme", "password": "securepass12345"}, headers=hdrs)
    client.delete("/users/removeme", headers=hdrs)
    users = client.get("/users", headers=hdrs).json()
    assert not any(u["username"] == "removeme" for u in users)


def test_delete_user_not_found_returns_404(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.delete("/users/nonexistent", headers=hdrs)
    assert resp.status_code == 404


def test_delete_own_account_returns_400(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.delete("/users/admin", headers=hdrs)
    assert resp.status_code == 400
    assert "own account" in resp.json()["detail"]


def test_delete_user_requires_manager_role(client: TestClient):
    hdrs = create_user_headers(client)
    resp = client.delete("/users/admin", headers=hdrs)
    assert resp.status_code == 403


def test_delete_user_requires_auth(client: TestClient):
    resp = client.delete("/users/admin")
    assert resp.status_code == 401
