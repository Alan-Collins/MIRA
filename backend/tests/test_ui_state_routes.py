"""GET/PUT /me/ui-state — small per-user UI flags that must outlive a browser.

The first consumer is the per-exercise-kind intro modal: a student should meet
it once, not once per device. localStorage cannot answer that (a lab machine, a
second browser, or a cleared profile re-nags), so the flag lives with the user.
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient


def _run(coro):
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


def _user(client: TestClient, username: str = "regular") -> str:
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


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_ui_state_requires_auth(client: TestClient):
    assert client.get("/me/ui-state").status_code == 401
    assert client.put("/me/ui-state/kind-intro:pair_coding", json={"value": "seen"}).status_code == 401


def test_ui_state_starts_empty(client: TestClient):
    token = _user(client)
    assert client.get("/me/ui-state", headers=_auth(token)).json()["state"] == {}


def test_setting_a_key_makes_it_readable(client: TestClient):
    token = _user(client)
    resp = client.put(
        "/me/ui-state/kind-intro:pair_coding",
        json={"value": "seen"},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert resp.json() == {"key": "kind-intro:pair_coding", "value": "seen"}

    state = client.get("/me/ui-state", headers=_auth(token)).json()["state"]
    assert state == {"kind-intro:pair_coding": "seen"}


def test_setting_the_same_key_twice_overwrites_rather_than_erroring(client: TestClient):
    """The client marks 'seen' on open and may re-send it after a reload."""
    token = _user(client)
    for value in ("seen", "seen-again"):
        assert client.put(
            "/me/ui-state/kind-intro:broken_code",
            json={"value": value},
            headers=_auth(token),
        ).status_code == 200

    state = client.get("/me/ui-state", headers=_auth(token)).json()["state"]
    assert state == {"kind-intro:broken_code": "seen-again"}


def test_keys_are_scoped_to_the_user(client: TestClient):
    alice = _user(client, "alice")
    bob = _user(client, "bob")
    client.put(
        "/me/ui-state/kind-intro:ta_office_hours",
        json={"value": "seen"},
        headers=_auth(alice),
    )

    assert client.get("/me/ui-state", headers=_auth(bob)).json()["state"] == {}


def test_multiple_keys_are_returned_together(client: TestClient):
    token = _user(client)
    for kind in ("pair_coding", "predict_run", "ai_assisted_dev"):
        client.put(f"/me/ui-state/kind-intro:{kind}", json={"value": "seen"}, headers=_auth(token))

    state = client.get("/me/ui-state", headers=_auth(token)).json()["state"]
    assert sorted(state) == [
        "kind-intro:ai_assisted_dev",
        "kind-intro:pair_coding",
        "kind-intro:predict_run",
    ]


def test_a_malformed_key_is_rejected(client: TestClient):
    """The table is client-writable, so the key shape is constrained."""
    token = _user(client)
    assert client.put(
        "/me/ui-state/not a valid key!",
        json={"value": "seen"},
        headers=_auth(token),
    ).status_code == 422


def test_an_over_long_key_is_rejected(client: TestClient):
    token = _user(client)
    assert client.put(
        f"/me/ui-state/{'k' * 200}",
        json={"value": "seen"},
        headers=_auth(token),
    ).status_code == 422


def test_an_over_long_value_is_rejected(client: TestClient):
    token = _user(client)
    assert client.put(
        "/me/ui-state/kind-intro:pair_coding",
        json={"value": "v" * 500},
        headers=_auth(token),
    ).status_code == 422
