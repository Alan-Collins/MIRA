"""One-time launch tickets for the LTI → SPA app-JWT handoff (Session 03).

After a verified LTI launch, MIRA mints its normal app JWT (``auth/tokens``) but must
not put it in the redirect URL — query strings land in access logs and browser history.
Instead we mint a short-lived, single-use *launch ticket* (mirroring
``auth/ws_tickets.py``), redirect the browser to the SPA landing route carrying only the
ticket, and let the SPA exchange it at ``POST /lti/exchange`` for ``{token, role,
username}``.

SECURITY: the ticket is consumed on **any** lookup (``consume`` pops first, then
validates freshness), so a failed or replayed exchange can never leave a live ticket
behind — matching ``consume_ticket``'s pop-first semantics. TTL is deliberately tiny
(≤60 s): the SPA redeems it immediately on mount.

The store is process-local (same multi-instance caveat as ``ws_tickets`` /
``launch_store``); fine for the single-instance MVP.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from typing import Callable

# Short — the SPA redeems on mount, right after the launch redirect. Long enough only
# for the browser to follow the 302 and boot the landing route.
_DEFAULT_TTL_SECONDS = 60.0


@dataclass(frozen=True)
class LaunchTicket:
    """The MIRA session handed to the SPA, mirroring ``/auth/login``'s response."""

    token: str
    role: str
    username: str


class LaunchTicketStore:
    """Process-local, single-use, TTL'd ``ticket`` → ``LaunchTicket`` map.

    ``clock`` is injectable so tests advance time deterministically. All access is
    single-threaded within the asyncio event loop, so no lock is needed (matching
    ``ws_tickets`` / ``launch_store``).
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _DEFAULT_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        # ticket -> (LaunchTicket, expiry deadline on the monotonic clock)
        self._entries: dict[str, tuple[LaunchTicket, float]] = {}

    def issue(self, token: str, role: str, username: str) -> str:
        """Mint a single-use ticket carrying an already-minted MIRA session."""
        ticket = secrets.token_hex(32)
        self._entries[ticket] = (
            LaunchTicket(token=token, role=role, username=username),
            self._clock() + self._ttl,
        )
        return ticket

    def consume(self, ticket: str) -> LaunchTicket | None:
        """Single-use lookup: removes the entry first, then checks freshness.

        Returns ``None`` if the ticket is unknown or expired. Because the pop happens
        before the expiry check, an expired-ticket lookup still evicts it — a failed
        exchange never leaves a live ticket behind.
        """
        entry = self._entries.pop(ticket, None)
        if entry is None:
            return None
        launch_ticket, expiry = entry
        if self._clock() > expiry:
            return None
        return launch_ticket

    def prune_expired(self) -> None:
        """Drop stale tickets so the store cannot grow unbounded."""
        now = self._clock()
        expired = [t for t, (_, exp) in self._entries.items() if now > exp]
        for t in expired:
            del self._entries[t]

    def __len__(self) -> int:
        return len(self._entries)
