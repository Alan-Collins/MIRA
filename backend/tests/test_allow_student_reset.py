"""Tests for allow_student_reset exercise setting."""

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


# ---------------------------------------------------------------------------
# create_exercise with allow_student_reset
# ---------------------------------------------------------------------------

def test_create_exercise_allow_student_reset_defaults_true(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    assert resp.json()["allow_student_reset"] is True


def test_create_exercise_allow_student_reset_false(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Locked", "allow_student_reset": False},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    assert resp.json()["allow_student_reset"] is False


def test_create_exercise_allow_student_reset_true_explicit(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Open", "allow_student_reset": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    assert resp.json()["allow_student_reset"] is True


# ---------------------------------------------------------------------------
# update_exercise with allow_student_reset
# ---------------------------------------------------------------------------

def test_update_exercise_can_disable_allow_student_reset(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"allow_student_reset": False},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["allow_student_reset"] is False


def test_update_exercise_can_enable_allow_student_reset(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex", "allow_student_reset": False},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"allow_student_reset": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["allow_student_reset"] is True


def test_update_exercise_omitting_allow_student_reset_preserves_value(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex", "allow_student_reset": False},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "New Title"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["allow_student_reset"] is False


# ---------------------------------------------------------------------------
# GET /exercises/active returns allow_student_reset (accessible to students)
# ---------------------------------------------------------------------------

def test_get_active_exercise_includes_allow_student_reset_true(client: TestClient):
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
    assert resp.json()["allow_student_reset"] is True


def test_get_active_exercise_includes_allow_student_reset_false(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Locked", "allow_student_reset": False},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    client.post(f"/exercises/{ex_id}/activate", headers={"Authorization": f"Bearer {token}"})

    user_token = _user_token(client)
    resp = client.get(
        "/exercises/active?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["allow_student_reset"] is False


# ---------------------------------------------------------------------------
# ExerciseResponse serialization
# ---------------------------------------------------------------------------

def test_exercise_response_includes_allow_student_reset(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Pair Ex", "allow_student_reset": False},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert "allow_student_reset" in data
    assert data["allow_student_reset"] is False
