"""POST /conversations accepts every kind the server knows how to route.

The accepted-kind list is written twice — once as the request model's ``kind``
Literal and once as ``_KIND_MAP`` — and the two silently drifted apart:
``ai_assisted_dev`` was added to the map (and to the persona registry's prefix
routing) but not to the Literal, so starting that exercise 422'd for every user.
The failure is invisible until someone opens the view in a browser, hence a test
that pins the two lists together and one that walks every kind through the route.

Covers:
- the request model's Literal and _KIND_MAP describe the same set of kinds
- POST /conversations succeeds for each kind, with the mapped conv_id prefix
- every created conv_id routes back to a persona kind
- an unknown kind is still rejected with 422
"""

from __future__ import annotations

from typing import get_args

from fastapi.testclient import TestClient

from mira.conversations.routes import _KIND_MAP, CreateConversationRequest
from mira.personas.registry import kind_for_conv_id


def _user_token(client: TestClient, username: str = "alice") -> str:
    mgr_token = client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    ).json()["token"]
    client.post(
        "/users",
        json={"username": username, "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr_token}"},
    )
    return client.post(
        "/auth/login", json={"username": username, "password": "securepass12345"}
    ).json()["token"]


def _literal_kinds() -> set[str]:
    return set(get_args(CreateConversationRequest.model_fields["kind"].annotation))


def test_accepted_kinds_match_kind_map() -> None:
    assert _literal_kinds() == set(_KIND_MAP)


def test_create_conversation_succeeds_for_every_kind(client: TestClient) -> None:
    token = _user_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    for kind, (_session_kind, prefix) in _KIND_MAP.items():
        resp = client.post("/conversations", json={"kind": kind}, headers=headers)
        assert resp.status_code == 200, f"{kind}: {resp.status_code} {resp.text}"
        conv_id = resp.json()["conv_id"]
        assert conv_id.startswith(f"{prefix}-"), f"{kind}: {conv_id}"
        # A conv_id the server hands out must route back to a persona kind, or
        # the session it names cannot be joined over the WebSocket.
        assert kind_for_conv_id(conv_id)


def test_create_conversation_rejects_unknown_kind(client: TestClient) -> None:
    token = _user_token(client)
    resp = client.post(
        "/conversations",
        json={"kind": "not_a_real_kind"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
