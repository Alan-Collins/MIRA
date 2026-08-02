"""POST /manager/users/{id}/reset-password — manager-issued password resets.

MIRA has no email on file for students by design, so the recovery path for a
forgotten password is the manager generating a fresh one from User Management.
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient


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


def make_user(client: TestClient, username: str = "student1", password: str = "securepass12345") -> int:
    resp = client.post(
        "/users",
        json={"username": username, "password": password, "role": "user"},
        headers=manager_headers(client),
    )
    assert resp.status_code == 201
    users = client.get("/manager/users", headers=manager_headers(client)).json()
    return next(u["id"] for u in users if u["username"] == username)


def test_reset_returns_working_password(client: TestClient):
    uid = make_user(client)
    resp = client.post(f"/manager/users/{uid}/reset-password", headers=manager_headers(client))
    assert resp.status_code == 200
    body = resp.json()
    assert body["username"] == "student1"
    new_password = body["password"]
    assert len(new_password) >= 12

    login = client.post("/auth/login", json={"username": "student1", "password": new_password})
    assert login.status_code == 200


def test_reset_invalidates_old_password(client: TestClient):
    uid = make_user(client)
    client.post(f"/manager/users/{uid}/reset-password", headers=manager_headers(client))

    login = client.post("/auth/login", json={"username": "student1", "password": "securepass12345"})
    assert login.status_code == 401


def test_reset_revokes_existing_sessions(client: TestClient):
    """A live session on a shared machine must not survive the reset."""
    uid = make_user(client)
    student = client.post(
        "/auth/login", json={"username": "student1", "password": "securepass12345"}
    ).json()["token"]
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {student}"}).status_code == 200

    client.post(f"/manager/users/{uid}/reset-password", headers=manager_headers(client))

    resp = client.get("/auth/me", headers={"Authorization": f"Bearer {student}"})
    assert resp.status_code == 401


def test_reset_rejects_passwordless_lti_account(client: TestClient):
    """Setting a password on an LTI account would create a Canvas bypass."""
    user_repo = client.app.state.user_repo
    user = _run(user_repo.create_external_user("lti:canvas:99", "user", preferred_name="Ada"))

    resp = client.post(
        f"/manager/users/{user.id}/reset-password", headers=manager_headers(client)
    )
    assert resp.status_code == 400
    assert "password login" in resp.json()["detail"].lower()


def test_reset_rejects_self(client: TestClient):
    users = client.get("/manager/users", headers=manager_headers(client)).json()
    admin_id = next(u["id"] for u in users if u["username"] == "admin")

    resp = client.post(
        f"/manager/users/{admin_id}/reset-password", headers=manager_headers(client)
    )
    assert resp.status_code == 400


def test_reset_unknown_user_returns_404(client: TestClient):
    resp = client.post("/manager/users/99999/reset-password", headers=manager_headers(client))
    assert resp.status_code == 404


def test_reset_requires_manager_role(client: TestClient):
    uid = make_user(client)
    student = client.post(
        "/auth/login", json={"username": "student1", "password": "securepass12345"}
    ).json()["token"]

    resp = client.post(
        f"/manager/users/{uid}/reset-password",
        headers={"Authorization": f"Bearer {student}"},
    )
    assert resp.status_code == 403


def test_reset_requires_auth(client: TestClient):
    uid = make_user(client)
    resp = client.post(f"/manager/users/{uid}/reset-password")
    assert resp.status_code == 401
