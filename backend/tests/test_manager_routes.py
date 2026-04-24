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
    os.environ["AIBIL_JWT_SECRET"] = "test-secret-for-testing-only"
    os.environ["AIBIL_DB_PATH"] = str(tmp_path / "test.sqlite")

    from aibil.config import get_settings
    get_settings.cache_clear()

    from aibil.server import create_app
    app = create_app()
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c

    get_settings.cache_clear()
    del os.environ["AIBIL_DB_PATH"]


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "changeme"})
    return resp.json()["token"]


def _user_token(client: TestClient) -> str:
    from aibil.auth.tokens import create_access_token
    from aibil.auth.models import User
    user = User(id=99, username="regular", role="user")
    return create_access_token(user)


def _create_user(client: TestClient) -> int:
    user_repo = client.app.state.user_repo

    async def _setup():
        user = await user_repo.create_user("alice", "password123", "user")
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
