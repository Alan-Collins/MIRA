"""GET /manager/stats/today — current-day engagement counts."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from .conftest import publishable_scope


def _manager_token(client: TestClient) -> str:
    return client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    ).json()["token"]


def _user_token(client: TestClient) -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "regular", "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login", json={"username": "regular", "password": "securepass12345"}
    ).json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_today_requires_manager(client: TestClient):
    assert client.get("/manager/stats/today").status_code == 401
    token = _user_token(client)
    assert client.get("/manager/stats/today", headers=_auth(token)).status_code == 403


def test_today_empty_database(client: TestClient):
    mgr = _manager_token(client)
    data = client.get("/manager/stats/today", headers=_auth(mgr)).json()
    assert data == {"active_users": 0, "messages": 0, "exercises_completed": 0}


def test_today_counts_active_users_messages_and_completed(client: TestClient):
    mgr = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": "T", "status": "available",
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, mgr),
        },
        headers=_auth(mgr),
    ).json()["id"]

    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    state_repo = client.app.state.user_exercise_state_repo

    async def _setup():
        user = await user_repo.create_user("bob", "securepass12345", "user")
        await repo.ensure_session("pair-today-1", kind="pair_coder", user_id=str(user.id))
        await repo.append_message("pair-today-1", "user", "hi")
        await repo.append_message("pair-today-1", "assistant", "hello")
        await state_repo.set_status(str(user.id), ex_id, status="finished")

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()

    data = client.get("/manager/stats/today", headers=_auth(mgr)).json()
    assert data["active_users"] == 1
    # The student's one turn. The persona's reply is not something anyone sent.
    assert data["messages"] == 1
    assert data["exercises_completed"] == 1
