"""Exercise HTTP endpoints: CRUD, activate, get_active."""

from __future__ import annotations

import os
import json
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


def _create_course_with_objective(client: TestClient, token: str) -> dict:
    course = client.post(
        "/courses",
        json={"slug": "intro-python-spring-2027", "title": "Intro Python"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"slug": "tuples", "title": "Tuples", "position": 1},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    objective = client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "tuple-mutability",
            "label": "Tuple mutability",
            "description": "Explain tuple immutability.",
            "success_criteria": "Student predicts tuple assignment raises TypeError.",
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    return {"course": course, "module": module, "objective": objective}


def _ta_topic(uid: str = "tuple-mutability-topic", question: str | None = None) -> dict:
    return {
        "uid": uid,
        "question": question or "Why are tuples immutable?",
        "expected_components": [
            {
                "objective_slug": "tuple-mutability",
                "component": "Student predicts tuple assignment raises TypeError.",
            }
        ],
    }


def _ta_exercise_payload(
    refs: dict,
    *,
    title: str = "TA Exercise",
    uid: str = "tuple-mutability-topic",
    status: str = "draft",
) -> dict:
    return {
        "kind": "ta_office_hours",
        "title": title,
        "course_run_id": refs["course"]["id"],
        "module_id": refs["module"]["id"],
        "status": status,
        "ta_topics": [_ta_topic(uid=uid)],
    }


# ---------------------------------------------------------------------------
# POST /exercises — create (manager only)
# ---------------------------------------------------------------------------

def test_create_exercise_success(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    resp = client.post(
        "/exercises",
        json=_ta_exercise_payload(refs, title="Intro Python"),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == "Intro Python"
    assert data["kind"] == "ta_office_hours"
    assert data["topics"] is None
    assert data["ta_topics"][0]["question"] == "Why are tuples immutable?"
    assert data["objective_references"] == [
        {
            "objective_slug": "tuple-mutability",
            "success_criteria": ["Student predicts tuple assignment raises TypeError."],
        }
    ]
    assert data["is_active"] is False


def test_create_ta_exercise_rejects_legacy_topics(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Intro Python", "topics": "Lists\nTuples"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert "ta_topics" in resp.json()["detail"]


def test_create_ta_exercise_requires_approved_objective_links(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    missing_link = _ta_exercise_payload(refs)
    missing_link["ta_topics"][0]["expected_components"][0]["objective_slug"] = "missing-objective"
    resp = client.post(
        "/exercises",
        json=missing_link,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert "Unknown objective_slug" in resp.json()["detail"]

    pending = client.post(
        f"/courses/{refs['course']['slug']}/objectives",
        json={
            "module_id": refs["module"]["id"],
            "slug": "candidate-objective",
            "label": "Candidate objective",
            "status": "candidate",
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    assert pending["status"] == "candidate"
    unapproved_link = _ta_exercise_payload(refs)
    unapproved_link["ta_topics"][0]["expected_components"][0]["objective_slug"] = "candidate-objective"
    resp = client.post(
        "/exercises",
        json=unapproved_link,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert "approved" in resp.json()["detail"]


def test_create_exercise_accepts_schedule_objectives_and_private_hidden_tests(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Tuple Drill",
            "slug": "tuple-drill",
            "course_run_id": refs["course"]["id"],
            "module_id": refs["module"]["id"],
            "status": "scheduled",
            "available_from": "2026-05-10T11:00:00+00:00",
            "available_until": "2026-05-11T11:00:00+00:00",
            "objective_references": [
                {
                    "objective_slug": "tuple-mutability",
                    "success_criteria": [
                        "Student predicts tuple item assignment raises TypeError.",
                    ],
                },
            ],
            "completion_criteria": "Student completes the tuple mutation explanation.",
            "hidden_tests": "assert solve() == 42",
            "hidden_test_language": "python",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["slug"] == "tuple-drill"
    assert data["course_run_id"] == refs["course"]["id"]
    assert data["module_id"] == refs["module"]["id"]
    assert data["status"] == "scheduled"
    assert data["objective_references"] == [
        {
            "objective_slug": "tuple-mutability",
            "success_criteria": [
                "Student predicts tuple item assignment raises TypeError.",
            ],
        },
    ]
    assert data["completion_criteria"] == "Student completes the tuple mutation explanation."
    assert data["hidden_tests"] == "assert solve() == 42"
    assert data["hidden_test_language"] == "python"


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
    refs = _create_course_with_objective(client, token)
    client.post(
        "/exercises",
        json=_ta_exercise_payload(refs, title="Ex1", uid="ex1-topic"),
        headers={"Authorization": f"Bearer {token}"},
    )
    client.post(
        "/exercises",
        json=_ta_exercise_payload(refs, title="Ex2", uid="ex2-topic"),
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
    refs = _create_course_with_objective(client, token)
    create_resp = client.post(
        "/exercises",
        json=_ta_exercise_payload(refs, title="Old"),
        headers={"Authorization": f"Bearer {token}"},
    )
    ex_id = create_resp.json()["id"]
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "New Title"},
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
        json={"kind": "pair_coding", "title": "Ex"},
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
        json={"kind": "pair_coding", "title": "Ex1", "status": "available"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    ex2_id = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Ex2", "status": "available"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    client.post(f"/exercises/{ex1_id}/activate", headers={"Authorization": f"Bearer {token}"})
    client.post(f"/exercises/{ex2_id}/activate", headers={"Authorization": f"Bearer {token}"})

    active_resp = client.get(
        "/exercises/active-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {token}"},
    )
    active_ids = {e["id"] for e in active_resp.json()}
    assert ex1_id in active_ids
    assert ex2_id in active_ids


def test_active_list_uses_scheduled_availability_and_hides_private_fields(client: TestClient):
    mgr = _manager_token(client)
    user = _user_token(client)
    visible_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Visible",
            "status": "available",
            "hidden_tests": "assert secret()",
            "hidden_test_language": "python",
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    future_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Future",
            "status": "scheduled",
            "available_from": "2026-05-10T13:00:00+00:00",
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    draft_id = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Draft", "status": "draft"},
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    expired_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Expired",
            "status": "available",
            "available_until": "2026-05-10T12:00:00+00:00",
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    archived_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Archived",
            "status": "archived",
            "archived_at": "2026-05-10T10:00:00+00:00",
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    resp = client.get(
        "/exercises/active-list?kind=pair_coding&at=2026-05-10T12:00:00+00:00",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert [item["id"] for item in data] == [visible_id]
    assert all("hidden_tests" not in item for item in data)
    assert all("hidden_test_language" not in item for item in data)
    assert {future_id, draft_id, expired_id, archived_id}.isdisjoint({item["id"] for item in data})


def test_student_ta_exercise_response_omits_expected_components(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = client.post(
        "/exercises",
        json=_ta_exercise_payload(refs, title="Visible TA", status="available"),
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    client.post(f"/exercises/{ex_id}/activate", headers={"Authorization": f"Bearer {mgr}"})

    user = _user_token(client)
    resp = client.get(
        "/exercises/active-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    item = resp.json()[0]
    assert item["ta_topics"] == [
        {"uid": "tuple-mutability-topic", "question": "Why are tuples immutable?"}
    ]
    assert item["objective_references"] == []
    assert item["completion_criteria"] is None
    assert "expected_components" not in json.dumps(item)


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
        json={"kind": "pair_coding", "title": "Live"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    client.post(f"/exercises/{ex_id}/activate", headers={"Authorization": f"Bearer {token}"})

    resp = client.get(
        "/exercises/active?kind=pair_coding",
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


def test_debug_availability_returns_reason_and_private_summary(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Future",
            "status": "scheduled",
            "available_from": "2026-05-10T13:00:00+00:00",
            "objective_references": [
                {
                    "objective_slug": "tuple-mutability",
                    "success_criteria": ["Student explains tuple immutability."],
                }
            ],
            "completion_criteria": "Student completes the explanation.",
            "hidden_tests": "assert solve() == 42",
            "hidden_test_language": "python",
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    resp = client.get(
        f"/exercises/{ex_id}/debug/availability?at=2026-05-10T12:00:00+00:00",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["visible"] is False
    assert data["reason"] == "before_available_from"
    assert data["hidden_tests_present"] is True
    assert data["hidden_test_language"] == "python"
    assert "hidden_tests" not in data
    assert data["objective_references"][0]["objective_slug"] == "tuple-mutability"
    assert data["completion_criteria"] == "Student completes the explanation."


# ---------------------------------------------------------------------------
# DELETE /exercises/{id} (manager only)
# ---------------------------------------------------------------------------

def test_delete_exercise_success(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "To Delete"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    resp = client.delete(
        f"/exercises/{ex_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 204
    list_resp = client.get(
        "/exercises?kind=pair_coding",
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
        json={"kind": "pair_coding", "title": "Ex"},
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
        json={"kind": "pair_coding", "title": "Ex"},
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
            json={"kind": "pair_coding", "title": f"Ex{i}", "status": "available" if i < 2 else "draft"},
            headers={"Authorization": f"Bearer {token}"},
        )
        ids.append(resp.json()["id"])
    client.post(f"/exercises/{ids[0]}/activate", headers={"Authorization": f"Bearer {token}"})
    client.post(f"/exercises/{ids[1]}/activate", headers={"Authorization": f"Bearer {token}"})

    resp = client.get(
        "/exercises/active-list?kind=pair_coding",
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

def test_create_exercise_assigns_persona_names_when_ta_topics_given(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    payload = _ta_exercise_payload(refs, title="Ex")
    payload["ta_topics"] = [
        _ta_topic(uid="lists", question="Why use lists?"),
        _ta_topic(uid="tuples", question="Why use tuples?"),
        _ta_topic(uid="dicts", question="Why use dicts?"),
    ]
    resp = client.post(
        "/exercises",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["persona_names"] is not None
    names = [n.strip() for n in data["persona_names"].split("\n") if n.strip()]
    assert len(names) == 3


def test_create_ta_exercise_rejects_missing_ta_topics(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert "at least one topic" in resp.json()["detail"]


def test_update_ta_topics_reassigns_persona_names(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    payload = _ta_exercise_payload(refs, title="Ex")
    payload["ta_topics"] = [
        _ta_topic(uid="lists", question="Why use lists?"),
        _ta_topic(uid="tuples", question="Why use tuples?"),
    ]
    ex_id = client.post(
        "/exercises",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    resp = client.put(
        f"/exercises/{ex_id}",
        json={
            "ta_topics": [
                _ta_topic(uid="lists", question="Why use lists?"),
                _ta_topic(uid="tuples", question="Why use tuples?"),
                _ta_topic(uid="dicts", question="Why use dicts?"),
            ],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["persona_names"] is not None
    names = [n.strip() for n in data["persona_names"].split("\n") if n.strip()]
    assert len(names) == 3


def test_update_without_ta_topics_preserves_persona_names(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    payload = _ta_exercise_payload(refs, title="Ex")
    payload["ta_topics"] = [
        _ta_topic(uid="lists", question="Why use lists?"),
        _ta_topic(uid="tuples", question="Why use tuples?"),
    ]
    ex_id = client.post(
        "/exercises",
        json=payload,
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
    refs = _create_course_with_objective(client, token)
    payload = _ta_exercise_payload(refs, title="Ex")
    payload["ta_topics"] = [
        _ta_topic(uid="a", question="A?"),
        _ta_topic(uid="b", question="B?"),
        _ta_topic(uid="c", question="C?"),
    ]
    resp = client.post(
        "/exercises",
        json=payload,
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
        json={"kind": "pair_coding", "title": "Ex1", "status": "available"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    ex2_id = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Ex2", "status": "available"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    client.post(f"/exercises/{ex1_id}/activate", headers={"Authorization": f"Bearer {token}"})
    client.post(f"/exercises/{ex2_id}/activate", headers={"Authorization": f"Bearer {token}"})

    resp = client.get(
        "/exercises/active-list?kind=pair_coding",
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
    refs = _create_course_with_objective(client, token)
    ex_id = client.post(
        "/exercises",
        json={
            **_ta_exercise_payload(refs, title="T"),
            "description": "keep me",
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    # Send a partial update with only title — description and TA topics must survive
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "Updated"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["title"] == "Updated"
    assert data["description"] == "keep me"
    assert data["topics"] is None
    assert data["ta_topics"][0]["uid"] == "tuple-mutability-topic"


def test_update_exercise_can_clear_manager_prompt(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "T", "manager_prompt": "hint"},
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
        json={"kind": "pair_coding", "title": "T"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"manager_prompt": "x" * 4001},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# GET /exercises/counts — count of active exercises per kind visible to user
# ---------------------------------------------------------------------------

def test_counts_no_exercises(client: TestClient):
    """Returns empty dict when no exercises exist."""
    token = _user_token(client)
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {"counts": {}}


def test_counts_inactive_exercise_not_counted(client: TestClient):
    """Returns 0 for a kind where an exercise exists but is not active."""
    mgr = _manager_token(client)
    client.post("/exercises", json={"kind": "pair_coding", "title": "Ex"}, headers={"Authorization": f"Bearer {mgr}"})
    token = _user_token(client)
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["counts"].get("pair_coding", 0) == 0


def test_counts_active_exercise_no_sessions_needed(client: TestClient):
    """Returns count=1 for an active exercise even if the student has no sessions."""
    mgr = _manager_token(client)
    ex_resp = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Ex"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    ex_id = ex_resp.json()["id"]
    client.post(
        f"/exercises/{ex_id}/activate",
        headers={"Authorization": f"Bearer {mgr}"},
    )

    token = _user_token(client)
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["counts"].get("pair_coding", 0) == 1


def test_counts_user_scoped_exercise_excluded_for_other_user(client: TestClient):
    """An active exercise targeted at another user is not counted for the requesting user."""
    import asyncio
    from mira.storage.exercise_repository import ExerciseRepository
    import os

    db_path = os.environ["MIRA_DB_PATH"]

    async def _seed():
        from mira.storage.sqlite import SqliteRepository
        repo = SqliteRepository(db_path)
        await repo.connect()
        ex_repo = ExerciseRepository(repo._conn)
        await ex_repo.create_user_exercise(
            kind="ta_office_hours",
            title="Custom",
            description=None,
            manager_prompt=None,
            topics=None,
            mode=None,
            focus=None,
            starter_code=None,
            starter_code_language=None,
            persona_names=None,
            created_by_user_id="manager",
            target_user_id="other_user",
        )
        await repo.close()

    asyncio.get_event_loop().run_until_complete(_seed())

    token = _user_token(client)  # authenticated as "regular", not "other_user"
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["counts"].get("ta_office_hours", 0) == 0
