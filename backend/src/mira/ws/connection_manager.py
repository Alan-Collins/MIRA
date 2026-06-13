"""Tracks active WebSocket connections keyed by conv_id."""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Protocol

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

    def __init__(self) -> None:
        self._conns: dict[str, set[_Sendable]] = defaultdict(set)

    def register(self, conv_id: str, ws: _Sendable) -> None:
        self._conns[conv_id].add(ws)

    def unregister(self, conv_id: str, ws: _Sendable) -> None:
        conns = self._conns.get(conv_id)
        if not conns:
            return
        conns.discard(ws)
        if not conns:
            self._conns.pop(conv_id, None)

    def connections(self, conv_id: str) -> set[_Sendable]:
        return set(self._conns.get(conv_id, set()))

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
