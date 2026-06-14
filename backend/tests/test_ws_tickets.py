"""Tests for one-time WebSocket authentication tickets (Issue 14).

The JWT is no longer passed in the ``/ws`` URL. Instead the client exchanges
its JWT (in the Authorization header) for a short-lived, single-use ticket via
``POST /auth/ws-ticket`` and presents that ticket as ``/ws?ticket=``.

Expiry is exercised by mocking ``time.monotonic`` — never by sleeping.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from mira.auth.models import User
from mira.auth import ws_tickets

TEST_ADMIN_PASSWORD = "StrongAdminPass1"


@pytest.fixture(autouse=True)
def _clear_ticket_store():
    ws_tickets._ws_tickets.clear()
    yield
    ws_tickets._ws_tickets.clear()


def _user(uid: int = 1) -> User:
    return User(id=uid, username=f"u{uid}", role="user")


# ---------------------------------------------------------------------------
# Store-level unit tests
# ---------------------------------------------------------------------------


def test_ws_ticket_single_use():
    """A ticket is consumed exactly once; the second lookup returns None."""
    ticket = ws_tickets.issue_ticket(_user())
    assert ws_tickets.consume_ticket(ticket) is not None
    assert ws_tickets.consume_ticket(ticket) is None


def test_ws_ticket_expired():
    """A ticket consumed after its TTL has elapsed returns None."""
    with patch("mira.auth.ws_tickets.time.monotonic", return_value=1000.0):
        ticket = ws_tickets.issue_ticket(_user())
    # Advance well past the TTL.
    with patch(
        "mira.auth.ws_tickets.time.monotonic",
        return_value=1000.0 + ws_tickets._TICKET_TTL + 1.0,
    ):
        assert ws_tickets.consume_ticket(ticket) is None


def test_prune_expired_removes_stale():
    """prune_expired drops stale tickets but keeps live ones."""
    with patch("mira.auth.ws_tickets.time.monotonic", return_value=1000.0):
        stale = ws_tickets.issue_ticket(_user(1))
    with patch(
        "mira.auth.ws_tickets.time.monotonic",
        return_value=1000.0 + ws_tickets._TICKET_TTL + 5.0,
    ):
        fresh = ws_tickets.issue_ticket(_user(2))
        ws_tickets.prune_expired()
    assert stale not in ws_tickets._ws_tickets
    assert fresh in ws_tickets._ws_tickets


# ---------------------------------------------------------------------------
# Endpoint + WebSocket upgrade tests
# ---------------------------------------------------------------------------


def _admin_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    return resp.json()["token"]


def test_ws_ticket_issued(client: TestClient):
    """POST /auth/ws-ticket returns 200 with a non-empty ticket for an authed user."""
    token = _admin_token(client)
    resp = client.post("/auth/ws-ticket", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["ticket"]


def test_ws_ticket_endpoint_requires_auth(client: TestClient):
    """An unauthenticated request to the ticket endpoint is rejected."""
    resp = client.post("/auth/ws-ticket")
    assert resp.status_code == 401


def test_ws_accepts_valid_ticket(client: TestClient):
    """A WebSocket upgrade with a freshly minted ticket is accepted."""
    token = _admin_token(client)
    ticket = client.post(
        "/auth/ws-ticket", headers={"Authorization": f"Bearer {token}"}
    ).json()["ticket"]
    with client.websocket_connect(
        f"/ws?ticket={ticket}", headers={"Origin": "http://localhost:5173"}
    ):
        pass  # connected successfully


def test_ws_rejects_invalid_ticket(client: TestClient):
    """An unknown ticket is rejected (close 4001)."""
    with pytest.raises(Exception):
        with client.websocket_connect(
            "/ws?ticket=not-a-real-ticket", headers={"Origin": "http://localhost:5173"}
        ):
            pass


def test_ws_rejects_no_ticket(client: TestClient):
    """A connection with no ticket is rejected."""
    with pytest.raises(Exception):
        with client.websocket_connect("/ws", headers={"Origin": "http://localhost:5173"}):
            pass


def test_ws_rejects_expired_ticket(client: TestClient):
    """A ticket that has expired before connect is rejected (close 4001)."""
    token = _admin_token(client)
    ticket = client.post(
        "/auth/ws-ticket", headers={"Authorization": f"Bearer {token}"}
    ).json()["ticket"]
    # Jump the clock far past the TTL so consume_ticket sees it as expired.
    with patch("mira.auth.ws_tickets.time.monotonic", return_value=1e18):
        with pytest.raises(Exception):
            with client.websocket_connect(
                f"/ws?ticket={ticket}", headers={"Origin": "http://localhost:5173"}
            ):
                pass
