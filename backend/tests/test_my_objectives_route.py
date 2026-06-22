"""GET /me/objectives — the student "My Skills" view."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _manager_token(client: TestClient) -> str:
    return client.post(
        "/auth/login",
        json={"username": "admin", "password": "StrongAdminPass1"},
    ).json()["token"]


def _user_token(client: TestClient, username: str = "regular") -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": username, "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login",
        json={"username": username, "password": "securepass12345"},
    ).json()["token"]


def _seed_course(client: TestClient, token: str) -> dict:
    course = client.post(
        "/courses",
        json={"slug": "intro-python", "title": "Intro Python"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"slug": "week-01", "title": "Week 1", "position": 1},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "lists",
            "label": "Lists",
            "description": "Lists basics",
            "success_criteria": "Student can describe lists.",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    return {"course": course, "module": module}


def test_my_objectives_requires_auth(client: TestClient):
    assert client.get("/me/objectives").status_code == 401


def test_my_objectives_returns_grouped_view_without_criteria(client: TestClient):
    mgr = _manager_token(client)
    refs = _seed_course(client, mgr)
    user = _user_token(client)

    data = client.get(
        f"/me/objectives?course_run_slug={refs['course']['slug']}",
        headers={"Authorization": f"Bearer {user}"},
    ).json()

    assert data["course_run"]["slug"] == "intro-python"
    section = data["modules"][0]
    assert section["module"]["title"] == "Week 1"
    obj = section["objectives"][0]
    assert obj["objective"]["slug"] == "lists"
    assert obj["student_state"] == "untouched"
    assert obj["can_test_out"] is True
    # The assessor's rubric is never exposed to students.
    assert "success_criteria" not in obj["objective"]
    assert "mastery_criteria" not in obj["objective"]


def test_my_objectives_no_resolvable_run_returns_empty(client: TestClient):
    user = _user_token(client)
    data = client.get(
        "/me/objectives",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    assert data == {"course_run": None, "modules": []}
