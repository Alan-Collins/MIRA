"""GET /exercises/{id}/student-view — single-exercise fetch for chat launch links."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from .conftest import app_uid, publishable_scope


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


def _make_pair(client: TestClient, mgr: str, *, title: str, status: str = "available") -> int:
    body = {"kind": "pair_coding", "title": title, "status": status}
    # A student-reachable exercise must carry a course run and an objective.
    body.update(publishable_scope(client, mgr))
    return client.post(
        "/exercises", json=body, headers={"Authorization": f"Bearer {mgr}"}
    ).json()["id"]


def _make_custom_for(client: TestClient, username: str, *, title: str) -> int:
    """Create a user-scoped custom exercise targeting ``username`` via the repo."""
    repo = client.app.state.exercise_repo
    loop = asyncio.get_event_loop()
    uid = loop.run_until_complete(app_uid(client, username))
    ex = loop.run_until_complete(
        repo.create_user_exercise(
            kind="pair_coding",
            title=title,
            created_by_user_id=str(uid),
            target_user_id=str(uid),
        )
    )
    return ex.id


def test_available_manager_exercise_is_fetchable(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Loops")
    user = _user_token(client)
    resp = client.get(
        f"/exercises/{ex_id}/student-view",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == ex_id
    assert body["kind"] == "pair_coding"
    assert body["title"] == "Loops"


def test_missing_exercise_returns_404(client: TestClient):
    user = _user_token(client)
    resp = client.get(
        "/exercises/999999/student-view",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 404


def test_scheduled_exercise_hidden_from_student(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Not yet", status="draft")
    user = _user_token(client)
    resp = client.get(
        f"/exercises/{ex_id}/student-view",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 404


def test_custom_exercise_visible_only_to_target(client: TestClient):
    _manager_token(client)
    owner = _user_token(client, "owner")
    other = _user_token(client, "other")
    ex_id = _make_custom_for(client, "owner", title="Just for owner")

    owner_resp = client.get(
        f"/exercises/{ex_id}/student-view",
        headers={"Authorization": f"Bearer {owner}"},
    )
    assert owner_resp.status_code == 200
    assert owner_resp.json()["title"] == "Just for owner"

    other_resp = client.get(
        f"/exercises/{ex_id}/student-view",
        headers={"Authorization": f"Bearer {other}"},
    )
    assert other_resp.status_code == 404
