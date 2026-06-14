"""One-time WebSocket authentication tickets (Issue 14).

The JWT must not travel in the ``/ws`` URL — query strings land in uvicorn and
reverse-proxy access logs and in browser history. Instead the client exchanges
its JWT (sent in the Authorization header of ``POST /auth/ws-ticket``) for a
short-lived, single-use ticket and presents that ticket as ``/ws?ticket=``.

The store is process-local; see ``.scratch/open_questions.md`` for the
multi-instance limitation.
"""

from __future__ import annotations

import secrets
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import User

# ticket -> (user, expiry as a time.monotonic() deadline)
_ws_tickets: dict[str, tuple["User", float]] = {}
_TICKET_TTL = 30.0  # seconds


def issue_ticket(user: "User") -> str:
    """Mint a single-use ticket for an already-authenticated user."""
    ticket = secrets.token_hex(32)
    _ws_tickets[ticket] = (user, time.monotonic() + _TICKET_TTL)
    return ticket


def consume_ticket(ticket: str) -> "User | None":
    """Single-use: removes the ticket on lookup. Returns ``None`` if the ticket
    is unknown or expired."""
    entry = _ws_tickets.pop(ticket, None)
    if entry is None:
        return None
    user, expiry = entry
    if time.monotonic() > expiry:
        return None
    return user


def prune_expired() -> None:
    """Drop stale tickets so the store cannot grow unbounded."""
    now = time.monotonic()
    expired = [k for k, (_, exp) in _ws_tickets.items() if now > exp]
    for k in expired:
        del _ws_tickets[k]
