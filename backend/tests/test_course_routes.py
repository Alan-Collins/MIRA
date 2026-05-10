"""Manager course routes and student-safe assignment context."""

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


def _manager_headers(client: TestClient) -> dict[str, str]:
    token = client.post(
        "/auth/login",
        json={"username": "admin", "password": "StrongAdminPass1"},
    ).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _user_headers(client: TestClient) -> dict[str, str]:
    mgr = _manager_headers(client)
    client.post(
        "/users",
        json={"username": "regular", "password": "securepass12345", "role": "user"},
        headers=mgr,
    )
    token = client.post(
        "/auth/login",
        json={"username": "regular", "password": "securepass12345"},
    ).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _create_course(client: TestClient, headers: dict[str, str]) -> dict:
    resp = client.post(
        "/courses",
        json={"slug": "cs1-spring", "title": "CS1 Spring", "timezone": "America/New_York"},
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()


def test_course_routes_require_manager_role(client: TestClient) -> None:
    headers = _user_headers(client)

    resp = client.get("/courses", headers=headers)

    assert resp.status_code == 403


def test_manager_can_create_update_and_read_course_records(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)

    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"slug": "week-01", "title": "Week 1", "position": 1},
        headers=headers,
    ).json()
    material = client.post(
        f"/courses/{course['slug']}/materials",
        json={
            "module_id": module["id"],
            "slug": "lists-notes",
            "title": "Lists Notes",
            "content_type": "markdown",
            "body": "# Lists\nPreserve this body.",
            "available_from": "2026-05-10T11:00:00+00:00",
        },
        headers=headers,
    ).json()
    assignment = client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "module_id": module["id"],
            "slug": "lists-hw",
            "title": "Lists HW",
            "prompt_body": "Practice lists",
            "solution_body": "Use append.",
            "release_at": "2026-05-10T11:00:00+00:00",
            "due_at": "2026-05-12T12:00:00+00:00",
            "solution_visible_from": "2026-05-13T12:00:00+00:00",
            "pre_due_help_policy": "hints_only",
            "post_due_help_policy": "worked_examples",
        },
        headers=headers,
    ).json()
    objective = client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "list-mutation",
            "label": "List mutation",
            "success_criteria": "Explains append side effects.",
        },
        headers=headers,
    ).json()

    update = client.put(
        f"/courses/{course['slug']}/materials/{material['id']}",
        json={"title": "Lists Notes Updated"},
        headers=headers,
    )
    detail = client.get(f"/courses/{course['slug']}", headers=headers)

    assert update.status_code == 200
    assert detail.status_code == 200
    data = detail.json()
    assert data["run"]["title"] == "CS1 Spring"
    assert data["materials"][0]["body"] == "# Lists\nPreserve this body."
    assert data["materials"][0]["title"] == "Lists Notes Updated"
    assert data["assignments"][0]["due_at"] == "2026-05-12T12:00:00+00:00"
    assert data["assignments"][0]["pre_due_help_policy"] == "hints_only"
    assert data["objectives"][0]["slug"] == objective["slug"]
    assert assignment["solution_body"] == "Use append."


def test_debug_visibility_returns_hidden_reasons_and_locked_solution(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    client.post(
        f"/courses/{course['slug']}/materials",
        json={
            "slug": "future-notes",
            "title": "Future Notes",
            "content_type": "text",
            "body": "later",
            "available_from": "2026-05-11T12:00:00+00:00",
        },
        headers=headers,
    )
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "slug": "future-hw",
            "title": "Future HW",
            "prompt_body": "Solve it",
            "solution_body": "Secret",
            "release_at": "2026-05-11T12:00:00+00:00",
            "solution_visible_from": "2026-05-12T12:00:00+00:00",
        },
        headers=headers,
    )

    resp = client.get(
        f"/courses/{course['slug']}/debug/visibility?at=2026-05-10T12:00:00+00:00",
        headers=headers,
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["materials"][0]["visible"] is False
    assert data["materials"][0]["reason"] == "before_available_from"
    assert data["assignments"][0]["visible"] is False
    assert data["assignments"][0]["solution_visible"] is False
    assert data["assignments"][0]["solution_body"] == "Secret"


def test_locked_assignment_solution_withheld_from_student_context(client: TestClient) -> None:
    manager_headers = _manager_headers(client)
    user_headers = _user_headers(client)
    course = _create_course(client, manager_headers)
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "slug": "locked-hw",
            "title": "Locked HW",
            "prompt_body": "Solve it",
            "solution_body": "Secret solution",
            "release_at": "2026-05-09T12:00:00+00:00",
            "solution_visible_from": "2026-05-12T12:00:00+00:00",
        },
        headers=manager_headers,
    )

    locked = client.get(
        f"/courses/{course['slug']}/assignments/locked-hw/context?at=2026-05-10T12:00:00+00:00",
        headers=user_headers,
    )
    debug = client.get(
        f"/courses/{course['slug']}/assignments/locked-hw/debug?at=2026-05-10T12:00:00+00:00",
        headers=manager_headers,
    )

    assert locked.status_code == 200
    assert locked.json()["solution_body"] is None
    assert locked.json()["solution_locked_reason"] == "before_solution_visible_from"
    assert debug.status_code == 200
    assert debug.json()["solution_body"] == "Secret solution"
    assert debug.json()["solution_visible"] is False
