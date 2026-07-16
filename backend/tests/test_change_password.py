"""POST /auth/change-password endpoint tests."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from mira.auth.tokens import create_access_token


def _run(coro):
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError("closed")
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


def manager_headers(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def create_user_and_headers(client: TestClient, username: str = "testuser", password: str = "securepass12345") -> dict:
    """Create a regular user and return auth headers."""
    mgr = manager_headers(client)
    client.post(
        "/users",
        json={"username": username, "password": password, "role": "user"},
        headers=mgr,
    )
    resp = client.post("/auth/login", json={"username": username, "password": password})
    return {"Authorization": f"Bearer {resp.json()['token']}"}


# ---------------------------------------------------------------------------
# Success cases
# ---------------------------------------------------------------------------

def test_change_password_success(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.post(
        "/auth/change-password",
        json={"current_password": "StrongAdminPass1", "new_password": "newpassword123"},
        headers=hdrs,
    )
    assert resp.status_code == 200
    assert resp.json()["message"] == "Password changed successfully"


def test_change_password_new_password_stored(client: TestClient):
    """After changing password, login with new password should succeed."""
    hdrs = manager_headers(client)
    client.post(
        "/auth/change-password",
        json={"current_password": "StrongAdminPass1", "new_password": "newpassword123"},
        headers=hdrs,
    )
    resp = client.post("/auth/login", json={"username": "admin", "password": "newpassword123"})
    assert resp.status_code == 200


def test_change_password_old_password_rejected_after_change(client: TestClient):
    """After changing password, the old password should no longer work."""
    hdrs = manager_headers(client)
    client.post(
        "/auth/change-password",
        json={"current_password": "StrongAdminPass1", "new_password": "newpassword123"},
        headers=hdrs,
    )
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    assert resp.status_code == 401


def test_change_password_works_for_regular_user(client: TestClient):
    hdrs = create_user_and_headers(client)
    resp = client.post(
        "/auth/change-password",
        json={"current_password": "securepass12345", "new_password": "newpassword123"},
        headers=hdrs,
    )
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Error cases
# ---------------------------------------------------------------------------

def test_change_password_wrong_current_returns_400(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.post(
        "/auth/change-password",
        json={"current_password": "wrongpassword", "new_password": "newpassword123"},
        headers=hdrs,
    )
    assert resp.status_code == 400
    assert "incorrect" in resp.json()["detail"].lower()


def test_change_password_short_new_password_returns_422(client: TestClient):
    hdrs = manager_headers(client)
    resp = client.post(
        "/auth/change-password",
        json={"current_password": "StrongAdminPass1", "new_password": "short"},
        headers=hdrs,
    )
    assert resp.status_code == 422


def test_change_password_requires_auth(client: TestClient):
    resp = client.post(
        "/auth/change-password",
        json={"current_password": "StrongAdminPass1", "new_password": "newpassword123"},
    )
    assert resp.status_code == 401


def test_change_password_passwordless_user_returns_400(client: TestClient):
    """A passwordless (LTI) user cannot use password login; change-password must
    return a clean 400, not crash with a 500 when the stored hash is NULL."""
    user_repo = client.app.state.user_repo
    user = _run(
        user_repo.create_external_user("lti:abc:123", "user", preferred_name="Ada")
    )
    token = create_access_token(user)
    resp = client.post(
        "/auth/change-password",
        json={"current_password": "whatever12345", "new_password": "newpassword123"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400
    assert "password login is not enabled" in resp.json()["detail"].lower()
