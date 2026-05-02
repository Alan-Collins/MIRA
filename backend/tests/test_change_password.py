"""POST /auth/change-password endpoint tests."""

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
