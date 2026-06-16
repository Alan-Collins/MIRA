"""Tracks active WebSocket connections keyed by conv_id."""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from typing import Any, Callable, Protocol

logger = logging.getLogger(__name__)


class _Sendable(Protocol):
    async def send_json(self, data: Any) -> None: ...


class _Closeable(Protocol):
    async def send_json(self, data: Any) -> None: ...
    async def close(self, code: int = ...) -> None: ...


class ConnectionManager:
    """In-memory conv_id → set of connected WebSockets.

    Drops a connection from the set if ``send_json`` raises, so a disconnect
    mid-broadcast doesn't poison future sends.
    """

    def __init__(self, *, now: Callable[[], float] = time.monotonic) -> None:
        self._conns: dict[str, set[_Sendable]] = defaultdict(set)
        # conv_id -> monotonic timestamp when its last socket dropped. Cleared
        # on (re)connect. Read by the backstop sweep to apply a disconnect-age
        # grace so transient drops don't fire the summarisation pipeline.
        self._disconnected_at: dict[str, float] = {}
        self._now = now

    def register(self, conv_id: str, ws: _Sendable) -> None:
        self._conns[conv_id].add(ws)
        # Reconnected (or first connect): no longer counts as disconnected.
        self._disconnected_at.pop(conv_id, None)

    def unregister(self, conv_id: str, ws: _Sendable) -> None:
        conns = self._conns.get(conv_id)
        if not conns:
            return
        conns.discard(ws)
        if not conns:
            self._conns.pop(conv_id, None)
            # Last socket gone: stamp the disconnect time for the grace check.
            self._disconnected_at[conv_id] = self._now()

    def connections(self, conv_id: str) -> set[_Sendable]:
        return set(self._conns.get(conv_id, set()))

    def is_connected(self, conv_id: str) -> bool:
        """True if at least one live socket is registered for ``conv_id``."""
        return bool(self._conns.get(conv_id))

    def active_conv_ids(self) -> list[str]:
        """conv_ids with at least one live socket. For ops monitoring."""
        return [conv_id for conv_id, socks in self._conns.items() if socks]

    def total_sockets(self) -> int:
        """Total number of live sockets across all conversations.

        A single user with two browser tabs on one conversation counts as two.
        """
        return sum(len(socks) for socks in self._conns.values())

    def disconnected_since(self, conv_id: str) -> float | None:
        """Seconds elapsed since the conv's last socket dropped.

        Returns ``None`` when the conv is currently connected *or* has no
        disconnect record (e.g. a session that predates this process after a
        restart). Callers should check :meth:`is_connected` first; a ``None``
        here on a not-connected conv means "no live socket and no recent
        disconnect to wait on", i.e. eligible to summarise immediately.
        """
        if self.is_connected(conv_id):
            return None
        ts = self._disconnected_at.get(conv_id)
        if ts is None:
            return None
        return self._now() - ts

    async def broadcast(self, conv_id: str, payload: dict[str, Any]) -> None:
        dead: list[_Sendable] = []
        for ws in self.connections(conv_id):
            try:
                await ws.send_json(payload)
            except Exception as exc:
                logger.warning("broadcast send failed on %s: %s", conv_id, exc)
                dead.append(ws)
        for ws in dead:
            self.unregister(conv_id, ws)

    async def close_conv(self, conv_id: str, code: int = 4001) -> None:
        """Close and unregister every socket on a conv_id.

        Used when a conversation's owner is deleted: any live socket must be
        torn down so it can't keep receiving broadcasts or sending frames.
        """
        for ws in self.connections(conv_id):
            try:
                await ws.close(code=code)  # type: ignore[attr-defined]
            except Exception as exc:
                logger.warning("close failed on %s: %s", conv_id, exc)
            self.unregister(conv_id, ws)
