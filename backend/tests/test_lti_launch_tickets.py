"""LaunchTicketStore: single-use, TTL'd, consume-on-failure semantics (Session 03)."""

from __future__ import annotations

from mira.lti.launch_tickets import LaunchTicketStore


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_issue_then_consume_returns_session():
    store = LaunchTicketStore()
    ticket = store.issue(token="jwt-abc", role="user", username="lti:x:1")
    got = store.consume(ticket)
    assert got is not None
    assert got.token == "jwt-abc"
    assert got.role == "user"
    assert got.username == "lti:x:1"


def test_ticket_is_single_use():
    store = LaunchTicketStore()
    ticket = store.issue(token="t", role="user", username="u")
    assert store.consume(ticket) is not None
    # Second redemption of the same ticket fails.
    assert store.consume(ticket) is None


def test_unknown_ticket_returns_none():
    store = LaunchTicketStore()
    assert store.consume("never-issued") is None


def test_expired_ticket_returns_none_and_is_consumed():
    clock = _Clock()
    store = LaunchTicketStore(ttl_seconds=60.0, clock=clock)
    ticket = store.issue(token="t", role="user", username="u")
    clock.advance(61.0)
    # Expired lookup returns None...
    assert store.consume(ticket) is None
    # ...and the entry was popped, so nothing lingers.
    assert len(store) == 0


def test_prune_expired_drops_stale_entries():
    clock = _Clock()
    store = LaunchTicketStore(ttl_seconds=60.0, clock=clock)
    store.issue(token="t", role="user", username="u")
    clock.advance(61.0)
    store.prune_expired()
    assert len(store) == 0
