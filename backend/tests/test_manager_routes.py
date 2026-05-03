"""Manager user routes: GET /manager/users/{user_id}/profile."""

from __future__ import annotations

import asyncio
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


def _create_user(client: TestClient) -> int:
    user_repo = client.app.state.user_repo

    async def _setup():
        user = await user_repo.create_user("alice", "securepass12345", "user")
        return user.id

    loop = asyncio.new_event_loop()
    user_id = loop.run_until_complete(_setup())
    loop.close()
    return user_id


def _insert_profile(client: TestClient, user_id: int, persona_name: str, profile_text: str) -> None:
    profile_repo = client.app.state.profile_repo

    async def _setup():
        await profile_repo.upsert_profile(str(user_id), persona_name, profile_text)

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()


# ---------------------------------------------------------------------------
# GET /manager/users/{user_id}/profile
# ---------------------------------------------------------------------------

def test_profile_returns_null_when_absent(client: TestClient):
    token = _manager_token(client)
    user_id = _create_user(client)
    resp = client.get(f"/manager/users/{user_id}/profile", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {"profile_text": None}


def test_profile_returns_text_when_present(client: TestClient):
    token = _manager_token(client)
    user_id = _create_user(client)
    _insert_profile(client, user_id, "unified", "Sample unified profile text.")
    resp = client.get(f"/manager/users/{user_id}/profile", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {"profile_text": "Sample unified profile text."}


def test_profile_requires_manager_role(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/users/1/profile", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# GET /manager/users — preferred_name field
# ---------------------------------------------------------------------------

def test_list_manager_users_includes_preferred_name(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/users", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    users = resp.json()
    admin = next(u for u in users if u["username"] == "admin")
    assert "preferred_name" in admin
    assert admin["preferred_name"] is None


# ---------------------------------------------------------------------------
# PATCH /manager/users/{id} — preferred_name
# ---------------------------------------------------------------------------

def test_patch_manager_user_sets_preferred_name(client: TestClient):
    token = _manager_token(client)
    user_id = _create_user(client)
    resp = client.patch(
        f"/manager/users/{user_id}",
        json={"preferred_name": "Alice"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["preferred_name"] == "Alice"


def test_patch_manager_user_role_and_preferred_name_together(client: TestClient):
    token = _manager_token(client)
    user_id = _create_user(client)
    resp = client.patch(
        f"/manager/users/{user_id}",
        json={"role": "manager", "preferred_name": "AliceTheManager"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["role"] == "manager"
    assert data["preferred_name"] == "AliceTheManager"


def test_patch_manager_user_role_only_preserves_preferred_name(client: TestClient):
    token = _manager_token(client)
    user_id = _create_user(client)
    client.patch(f"/manager/users/{user_id}", json={"preferred_name": "Alice"}, headers={"Authorization": f"Bearer {token}"})
    resp = client.patch(f"/manager/users/{user_id}", json={"role": "manager"}, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["preferred_name"] == "Alice"
