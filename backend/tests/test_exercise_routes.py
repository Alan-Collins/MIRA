"""Exercise HTTP endpoints: CRUD, activate, get_active."""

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


def test_activate_second_exercise_keeps_first_active(client: TestClient):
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
        "/exercises/active-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    active_ids = {e["id"] for e in active_resp.json()}
    assert ex1_id in active_ids
    assert ex2_id in active_ids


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


# ---------------------------------------------------------------------------
# GET /exercises/active-list?kind=... (any authenticated user) — NEW
# ---------------------------------------------------------------------------

def test_active_list_returns_all_active_exercises(client: TestClient):
    token = _manager_token(client)
    ids = []
    for i in range(3):
        resp = client.post(
            "/exercises",
            json={"kind": "ta_office_hours", "title": f"Ex{i}"},
            headers={"Authorization": f"Bearer {token}"},
        )
        ids.append(resp.json()["id"])
    client.post(f"/exercises/{ids[0]}/activate", headers={"Authorization": f"Bearer {token}"})
    client.post(f"/exercises/{ids[1]}/activate", headers={"Authorization": f"Bearer {token}"})

    resp = client.get(
        "/exercises/active-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    active_ids = {e["id"] for e in resp.json()}
    assert ids[0] in active_ids
    assert ids[1] in active_ids
    assert ids[2] not in active_ids


def test_active_list_accessible_by_regular_user(client: TestClient):
    token = _user_token(client)
    resp = client.get(
        "/exercises/active-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200


def test_active_list_requires_auth(client: TestClient):
    resp = client.get("/exercises/active-list?kind=ta_office_hours")
    assert resp.status_code == 401


def test_active_list_empty_when_none_active(client: TestClient):
    token = _manager_token(client)
    resp = client.get(
        "/exercises/active-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json() == []


# ---------------------------------------------------------------------------
# persona_names auto-assignment — NEW
# ---------------------------------------------------------------------------

def test_create_exercise_assigns_persona_names_when_topics_given(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex", "topics": "Lists\n---\nTuples\n---\nDicts"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["persona_names"] is not None
    names = [n.strip() for n in data["persona_names"].split("\n") if n.strip()]
    assert len(names) == 3


def test_create_exercise_no_persona_names_when_no_topics(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    assert resp.json()["persona_names"] is None


def test_update_topics_reassigns_persona_names(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex", "topics": "Lists\n---\nTuples"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    resp = client.put(
        f"/exercises/{ex_id}",
        json={"topics": "Lists\n---\nTuples\n---\nDicts"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["persona_names"] is not None
    names = [n.strip() for n in data["persona_names"].split("\n") if n.strip()]
    assert len(names) == 3


def test_update_without_topics_preserves_persona_names(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex", "topics": "Lists\n---\nTuples"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    original_names = client.get(
        "/exercises?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    ).json()[0]["persona_names"]

    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "Updated Title"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.json()["persona_names"] == original_names


def test_persona_names_from_pool(client: TestClient):
    """Names assigned are from the defined name pool."""
    _NAME_POOL = {
        "Alistair", "Kai", "Jaideep", "Hailan", "Claire", "Aisha", "Taira", "Bairu",
        "Maiko", "Abigail", "Rosaida", "Jaime", "Jaira", "Jairo", "Raid", "Naim",
        "Jai", "Jaimal", "Zain", "Baicheng", "Kaijun", "Daiki", "Naito", "Mailo",
        "Shai", "Nairi",
    }
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex", "topics": "A\n---\nB\n---\nC"},
        headers={"Authorization": f"Bearer {token}"},
    )
    names = [n.strip() for n in resp.json()["persona_names"].split("\n") if n.strip()]
    for name in names:
        assert name in _NAME_POOL


# ---------------------------------------------------------------------------
# activate does not deactivate others — NEW
# ---------------------------------------------------------------------------

def test_activate_does_not_deactivate_others(client: TestClient):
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

    resp = client.get(
        "/exercises/active-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    active_ids = {e["id"] for e in resp.json()}
    assert ex1_id in active_ids
    assert ex2_id in active_ids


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


# ---------------------------------------------------------------------------
# Field length validation — Issue 12
# ---------------------------------------------------------------------------

def test_create_exercise_title_too_long(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "x" * 201},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_create_exercise_manager_prompt_too_long(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "T", "manager_prompt": "x" * 4001},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_create_exercise_topics_too_long(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "T", "topics": "x" * 8001},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_create_exercise_starter_code_too_long(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "T", "starter_code": "x" * 32001},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_update_exercise_limits_enforced(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "T"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"manager_prompt": "x" * 4001},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# GET /exercises/counts — per-kind session counts for current user
# ---------------------------------------------------------------------------

def test_counts_no_exercises(client: TestClient):
    """Returns empty dict when user has no sessions linked to exercises."""
    token = _user_token(client)
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {"counts": {}}


def test_counts_with_no_sessions(client: TestClient):
    """Returns 0 for a kind where exercises exist but user has no sessions."""
    mgr = _manager_token(client)
    client.post("/exercises", json={"kind": "ta_office_hours", "title": "Ex"}, headers={"Authorization": f"Bearer {mgr}"})
    token = _user_token(client)
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    # No sessions exist for this user, so counts is empty
    assert resp.json()["counts"].get("ta_office_hours", 0) == 0


def test_counts_with_session(client: TestClient):
    """Returns count=1 after a session linked to an exercise is created."""
    import asyncio
    from mira.storage.sqlite import SqliteRepository
    import os

    mgr = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex"},
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    db_path = os.environ["MIRA_DB_PATH"]

    async def _seed():
        repo = SqliteRepository(db_path)
        await repo.connect()
        await repo.ensure_session("office_hours-test1", kind="student", user_id="regular")
        await repo.set_session_exercise("office_hours-test1", ex_id)
        await repo.close()

    asyncio.get_event_loop().run_until_complete(_seed())

    token = _user_token(client)
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["counts"].get("ta_office_hours", 0) == 1


def test_counts_excludes_other_users(client: TestClient):
    """Session belonging to another user is not counted."""
    import asyncio
    from mira.storage.sqlite import SqliteRepository
    import os

    mgr = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex"},
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    db_path = os.environ["MIRA_DB_PATH"]

    async def _seed():
        repo = SqliteRepository(db_path)
        await repo.connect()
        # Session belongs to "other_user", not "regular"
        await repo.ensure_session("office_hours-other", kind="student", user_id="other_user")
        await repo.set_session_exercise("office_hours-other", ex_id)
        await repo.close()

    asyncio.get_event_loop().run_until_complete(_seed())

    token = _user_token(client)
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["counts"].get("ta_office_hours", 0) == 0
