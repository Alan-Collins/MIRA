"""Cookie-free, single-use ``state``/``nonce`` store for the LTI OIDC round trip.

Canvas embeds MIRA cross-site, so the OIDC ``state``/``nonce`` handshake must not
depend on third-party iframe cookies. We mint both server-side on login-init
(Session 03's ``/lti/login``), keyed by the ``state`` value that rides in the
redirect URL, and consume them single-use on launch — mirroring the process-local,
TTL'd pattern in ``auth/ws_tickets.py`` (same multi-instance caveat: a
horizontally-scaled deployment needs a shared store; fine for the single-instance MVP).

SECURITY (review V2): unlike ``ws_tickets`` — where minting requires a valid JWT —
this store is fed by the *unauthenticated* ``/lti/login`` endpoint, so anonymous
traffic could otherwise grow it without bound. It is therefore hard-capped: once the
cap is reached, the oldest live entries are evicted on insert. Worst case under flood
is "new launches temporarily denied", never process death. A short TTL (≤5 minutes)
and per-``state`` single-use consumption keep the live set small in normal operation.
"""

from __future__ import annotations

import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable

# TTL well under Canvas's own launch window; long enough for a human round trip,
# short enough to keep the live set tiny and shrink any replay window.
_DEFAULT_TTL_SECONDS = 300.0  # 5 minutes
# Hard ceiling on live entries (review V2). At ~5k the store is a few MB; past it we
# evict the oldest so anonymous floods cannot exhaust memory.
_DEFAULT_MAX_ENTRIES = 5_000


@dataclass(frozen=True)
class LaunchState:
    """Per-launch handshake data persisted between ``/lti/login`` and ``/lti/launch``.

    ``nonce`` is echoed inside the signed ``id_token`` and checked by the verifier;
    ``issuer`` / ``client_id`` pin the launch to the registration that minted it.
    """

    state: str
    nonce: str
    issuer: str
    client_id: str


class LaunchStore:
    """Process-local, single-use, TTL'd, hard-capped ``state`` → ``LaunchState`` map.

    ``clock`` is injectable so tests can advance time deterministically without
    sleeping. All access is single-threaded within the asyncio event loop, so no lock
    is needed (matching ``ws_tickets``).
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = _DEFAULT_TTL_SECONDS,
        max_entries: int = _DEFAULT_MAX_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._clock = clock
        # Insertion-ordered so the oldest entry is always at the front for eviction.
        # value = (LaunchState, expiry deadline on the monotonic clock)
        self._entries: "OrderedDict[str, tuple[LaunchState, float]]" = OrderedDict()

    def mint(self, issuer: str, client_id: str) -> LaunchState:
        """Create and store a fresh ``state``+``nonce`` pair for a login-init.

        Enforces the hard cap *before* inserting so the store can never exceed it:
        expired entries are pruned first, then the oldest survivors are evicted if
        still at capacity.
        """
        self._evict_to_fit()
        state = secrets.token_hex(32)
        nonce = secrets.token_hex(32)
        entry = LaunchState(
            state=state, nonce=nonce, issuer=issuer, client_id=client_id
        )
        self._entries[state] = (entry, self._clock() + self._ttl)
        return entry

    def consume(self, state: str) -> LaunchState | None:
        """Single-use lookup: removes the entry. ``None`` if unknown or expired."""
        entry = self._entries.pop(state, None)
        if entry is None:
            return None
        launch_state, expiry = entry
        if self._clock() > expiry:
            return None
        return launch_state

    def prune_expired(self) -> None:
        """Drop stale entries so the store cannot grow unbounded between mints."""
        now = self._clock()
        expired = [s for s, (_, exp) in self._entries.items() if now > exp]
        for s in expired:
            del self._entries[s]

    def _evict_to_fit(self) -> None:
        """Ensure there is room for one more entry without exceeding the cap."""
        self.prune_expired()
        # Evict oldest until strictly below the cap (leaves room for the new insert).
        while len(self._entries) >= self._max_entries:
            self._entries.popitem(last=False)

    def __len__(self) -> int:
        return len(self._entries)
