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
    section = client.post(
        f"/courses/{course['slug']}/sections",
        json={"slug": "unit-1", "title": "Unit 1"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section["id"], "slug": "week-01", "title": "Week 1", "position": 1},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "lists",
            "label": "Lists",
            "description": "Lists basics",
            "criteria": [{"label": "Student can describe lists"}],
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
    module_group = data["sections"][0]["modules"][0]
    assert module_group["module"]["title"] == "Week 1"
    obj = module_group["objectives"][0]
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
    assert data == {"course_run": None, "optout_enabled": False, "sections": []}


def _enable_optout(client: TestClient, mgr: str) -> None:
    client.patch(
        "/manager/config",
        json={"updates": {"student_objective_optout_enabled": "true"}},
        headers={"Authorization": f"Bearer {mgr}"},
    )


def _first_objective(client: TestClient, user: str) -> dict:
    data = client.get(
        "/me/objectives?course_run_slug=intro-python",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    return data["sections"][0]["modules"][0]["objectives"][0]


def test_optout_disabled_by_default_rejects_and_hides(client: TestClient):
    mgr = _manager_token(client)
    _seed_course(client, mgr)
    user = _user_token(client)
    obj = _first_objective(client, user)

    # Default off: flag is false and the endpoint is forbidden.
    data = client.get(
        "/me/objectives?course_run_slug=intro-python",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    assert data["optout_enabled"] is False
    assert obj["opted_out"] is False

    resp = client.post(
        f"/me/objectives/{obj['objective_id']}/optout",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 403


def test_optout_set_and_clear_when_enabled(client: TestClient):
    mgr = _manager_token(client)
    _seed_course(client, mgr)
    _enable_optout(client, mgr)
    user = _user_token(client)
    obj = _first_objective(client, user)
    oid = obj["objective_id"]

    assert client.post(
        f"/me/objectives/{oid}/optout",
        headers={"Authorization": f"Bearer {user}"},
    ).status_code == 204

    after = _first_objective(client, user)
    assert after["opted_out"] is True

    assert client.delete(
        f"/me/objectives/{oid}/optout",
        headers={"Authorization": f"Bearer {user}"},
    ).status_code == 204
    assert _first_objective(client, user)["opted_out"] is False


def test_optout_ignored_when_manager_disables(client: TestClient):
    mgr = _manager_token(client)
    _seed_course(client, mgr)
    _enable_optout(client, mgr)
    user = _user_token(client)
    oid = _first_objective(client, user)["objective_id"]
    client.post(f"/me/objectives/{oid}/optout", headers={"Authorization": f"Bearer {user}"})
    assert _first_objective(client, user)["opted_out"] is True

    # Manager turns it off → stored opt-out is ignored, objective reappears.
    client.patch(
        "/manager/config",
        json={"updates": {"student_objective_optout_enabled": "false"}},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    after = _first_objective(client, user)
    assert after["opted_out"] is False
