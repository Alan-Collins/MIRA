"""Exercise HTTP endpoints: CRUD, activate, get_active."""

from __future__ import annotations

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
    client.post("/auth/login", json={"username": "admin", "password": "changeme"})
    # Create a regular user
    from aibil.auth.tokens import create_access_token
    from aibil.auth.models import User
    user = User(id=99, username="regular", role="user")
    return create_access_token(user)


# ---------------------------------------------------------------------------
# POST /exercises — create (manager only)
# ---------------------------------------------------------------------------

def test_create_exercise_success(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Intro Python", "topics": "Lists\nTuples"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == "Intro Python"
    assert data["kind"] == "ta_office_hours"
    assert data["is_active"] is False


def test_create_exercise_unauthenticated(client: TestClient):
    resp = client.post("/exercises", json={"kind": "ta_office_hours", "title": "T"})
    assert resp.status_code == 401


def test_create_exercise_non_manager(client: TestClient):
    token = _user_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "T"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# GET /exercises?kind=... — list (manager only)
# ---------------------------------------------------------------------------

def test_list_exercises_success(client: TestClient):
    token = _manager_token(client)
    client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex1"},
        headers={"Authorization": f"Bearer {token}"},
    )
    client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex2"},
        headers={"Authorization": f"Bearer {token}"},
    )
    resp = client.get(
        "/exercises?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    titles = {e["title"] for e in resp.json()}
    assert "Ex1" in titles
    assert "Ex2" in titles


def test_list_exercises_unauthenticated(client: TestClient):
    resp = client.get("/exercises?kind=ta_office_hours")
    assert resp.status_code == 401


def test_list_exercises_non_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get(
        "/exercises?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# PUT /exercises/{id} — update (manager only)
# ---------------------------------------------------------------------------

def test_update_exercise_success(client: TestClient):
    token = _manager_token(client)
    create_resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Old"},
        headers={"Authorization": f"Bearer {token}"},
    )
    ex_id = create_resp.json()["id"]
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "New Title", "topics": "A\nB"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["title"] == "New Title"


def test_update_exercise_not_found(client: TestClient):
    token = _manager_token(client)
    resp = client.put(
        "/exercises/9999",
        json={"title": "x"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_update_exercise_unauthenticated(client: TestClient):
    resp = client.put("/exercises/1", json={"title": "x"})
    assert resp.status_code == 401


def test_update_exercise_non_manager(client: TestClient):
    token = _user_token(client)
    resp = client.put(
        "/exercises/1",
        json={"title": "x"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# POST /exercises/{id}/activate (manager only)
# ---------------------------------------------------------------------------

def test_activate_exercise_success(client: TestClient):
    token = _manager_token(client)
    create_resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex"},
        headers={"Authorization": f"Bearer {token}"},
    )
    ex_id = create_resp.json()["id"]
    resp = client.post(
        f"/exercises/{ex_id}/activate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["is_active"] is True


def test_activate_deactivates_previous(client: TestClient):
    token = _manager_token(client)
    ex1_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex1"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    ex2_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex2"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    client.post(f"/exercises/{ex1_id}/activate", headers={"Authorization": f"Bearer {token}"})
    client.post(f"/exercises/{ex2_id}/activate", headers={"Authorization": f"Bearer {token}"})

    active_resp = client.get(
        "/exercises/active?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert active_resp.json()["id"] == ex2_id


def test_activate_exercise_not_found(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/9999/activate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_activate_exercise_unauthenticated(client: TestClient):
    resp = client.post("/exercises/1/activate")
    assert resp.status_code == 401


def test_activate_exercise_non_manager(client: TestClient):
    token = _user_token(client)
    resp = client.post(
        "/exercises/1/activate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# GET /exercises/active?kind=... (any authenticated user)
# ---------------------------------------------------------------------------

def test_get_active_returns_null_when_none(client: TestClient):
    token = _manager_token(client)
    resp = client.get(
        "/exercises/active?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json() is None


def test_get_active_returns_active_exercise(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Live"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    client.post(f"/exercises/{ex_id}/activate", headers={"Authorization": f"Bearer {token}"})

    resp = client.get(
        "/exercises/active?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["title"] == "Live"


def test_get_active_accessible_by_regular_user(client: TestClient):
    token = _user_token(client)
    resp = client.get(
        "/exercises/active?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200


def test_get_active_unauthenticated(client: TestClient):
    resp = client.get("/exercises/active?kind=ta_office_hours")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# DELETE /exercises/{id} (manager only)
# ---------------------------------------------------------------------------

def test_delete_exercise_success(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "To Delete"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    resp = client.delete(
        f"/exercises/{ex_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 204
    list_resp = client.get(
        "/exercises?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    ids = [e["id"] for e in list_resp.json()]
    assert ex_id not in ids


def test_delete_exercise_not_found(client: TestClient):
    token = _manager_token(client)
    resp = client.delete(
        "/exercises/9999",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_delete_exercise_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.delete(
        "/exercises/1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# POST /exercises/{id}/deactivate (manager only)
# ---------------------------------------------------------------------------

def test_deactivate_exercise_success(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    # Activate it first so is_active is True
    client.post(f"/exercises/{ex_id}/activate", headers={"Authorization": f"Bearer {token}"})
    resp = client.post(
        f"/exercises/{ex_id}/deactivate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False


def test_deactivate_exercise_idempotent(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    # Exercise starts inactive — deactivating again should still succeed
    resp = client.post(
        f"/exercises/{ex_id}/deactivate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False


def test_deactivate_exercise_not_found(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/9999/deactivate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_deactivate_exercise_unauthenticated(client: TestClient):
    resp = client.post("/exercises/1/deactivate")
    assert resp.status_code == 401


def test_deactivate_exercise_non_manager(client: TestClient):
    token = _user_token(client)
    resp = client.post(
        "/exercises/1/deactivate",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_partial_update_does_not_erase_unset_fields(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "T", "description": "keep me", "topics": "keep too"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    # Send a partial update with only title — description and topics must survive
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "Updated"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["title"] == "Updated"
    assert data["description"] == "keep me"
    assert data["topics"] == "keep too"


def test_update_exercise_can_clear_manager_prompt(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "T", "manager_prompt": "hint"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "T", "description": None, "topics": None, "manager_prompt": None},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["manager_prompt"] is None
