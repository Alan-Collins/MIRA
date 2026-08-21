"""GET /me/stats — the student dashboard summary (exercises + objectives)."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from mira.learning.student_stats import summarize_objective_mastery

from .conftest import app_uid, publishable_scope


def _run(coro):
    """Run a coroutine from a sync test, tolerant of an earlier test having closed
    the default event loop (some suites call asyncio.run(), which nulls it). We
    recreate and re-install a loop rather than depend on get_event_loop() alone."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError("closed")
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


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


def _make_pair(client: TestClient, mgr: str, title: str, status: str = "available") -> int:
    return client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": title, "status": status,
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, mgr),
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_my_stats_requires_auth(client: TestClient):
    assert client.get("/me/stats").status_code == 401


def test_my_stats_zero_without_content(client: TestClient):
    user = _user_token(client)
    data = client.get("/me/stats", headers=_auth(user)).json()
    assert data["exercises"] == {"completed": 0, "total": 0}
    assert data["objectives"] == {"mastered": 0, "total": 0}


def test_my_stats_counts_available_and_completed_exercises(client: TestClient):
    mgr = _manager_token(client)
    ex1 = _make_pair(client, mgr, "Ex1")
    _make_pair(client, mgr, "Ex2")
    user = _user_token(client)

    uid = _run(app_uid(client, "regular"))
    repo = client.app.state.user_exercise_state_repo
    _run(repo.set_status(str(uid), ex1, status="finished"))

    data = client.get("/me/stats", headers=_auth(user)).json()
    assert data["exercises"] == {"completed": 1, "total": 2}


def test_my_stats_excludes_draft_exercises_from_total(client: TestClient):
    mgr = _manager_token(client)
    _make_pair(client, mgr, "Available")
    _make_pair(client, mgr, "Draft", status="draft")
    user = _user_token(client)

    data = client.get("/me/stats", headers=_auth(user)).json()
    assert data["exercises"] == {"completed": 0, "total": 1}


# --- summarize_objective_mastery (pure) ---------------------------------------


def _view(*states: str, opted_out: set[int] = frozenset()) -> dict:
    objectives = [
        {"student_state": s, "opted_out": i in opted_out}
        for i, s in enumerate(states)
    ]
    return {"sections": [{"modules": [{"objectives": objectives}]}]}


def test_summarize_counts_mastered_over_total():
    view = _view("mastered", "partial", "mastered", "untouched")
    assert summarize_objective_mastery(view) == {"mastered": 2, "total": 4}


def test_summarize_excludes_opted_out_objectives():
    view = _view("mastered", "mastered", opted_out={1})
    assert summarize_objective_mastery(view) == {"mastered": 1, "total": 1}


def test_summarize_empty_view():
    assert summarize_objective_mastery({"sections": []}) == {"mastered": 0, "total": 0}
