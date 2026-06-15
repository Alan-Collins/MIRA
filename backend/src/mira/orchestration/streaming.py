"""Broadcast-side bridges for streamed assistant replies.

Decoupled from ChatService: a ``ReplyStream`` takes a ``broadcast`` callable
(``async (conv_id, BaseModel) -> None``) so persona handlers can construct one
without importing ChatService.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Awaitable, Callable

from pydantic import BaseModel

from ..llm.json_stream import ResponseMessageExtractor
from ..ws.protocol import ChatChunk, ChatDone

Broadcast = Callable[[str, BaseModel], Awaitable[None]]


class ReplyStream:
    """Broadcast-side state for one streamed assistant reply.

    Bridges AnthropicClient's on_delta callback (plus ``commit_segment`` for
    tool-use preambles and ``on_reset`` for discarded attempts) to the
    ChatChunk/ChatDone wire contract (see ws/protocol.py). ``end()`` reports
    whether chunks were actually broadcast so callers can fall back to the
    legacy ServerChatMessage when nothing streamed.
    """

    def __init__(self, broadcast: Broadcast, conv_id: str, sender: str) -> None:
        self._broadcast = broadcast
        self._conv_id = conv_id
        self._sender = sender
        self.open = False

    async def on_delta(self, delta: str) -> None:
        self.open = True
        await self._broadcast(
            self._conv_id,
            ChatChunk(conv_id=self._conv_id, sender=self._sender, delta=delta),
        )

    async def on_reset(self) -> None:
        if not self.open:
            return
        self.open = False
        await self._broadcast(
            self._conv_id,
            ChatChunk(conv_id=self._conv_id, sender=self._sender, delta="", reset=True),
        )

    async def commit_segment(self, ts: str | None = None) -> None:
        """Finalize the current bubble (ChatDone) so it stays visible.

        Unlike :meth:`on_reset` (which discards the bubble), this keeps the
        streamed preamble on screen; the next delta opens a fresh bubble. Used
        when a tool-use iteration's preamble should be persisted as its own
        message rather than thrown away.
        """
        if not self.open:
            return
        self.open = False
        await self._broadcast(
            self._conv_id,
            ChatDone(
                conv_id=self._conv_id,
                ts=ts or datetime.now(timezone.utc).isoformat(),
            ),
        )

    async def end(self, ts: str | None = None) -> bool:
        """Broadcast ChatDone if chunks are pending; True when the reply streamed."""
        if not self.open:
            return False
        self.open = False
        await self._broadcast(
            self._conv_id,
            ChatDone(
                conv_id=self._conv_id,
                ts=ts or datetime.now(timezone.utc).isoformat(),
            ),
        )
        return True


class JsonReplyStream:
    """Adapts a :class:`ReplyStream` to JSON-persona deltas.

    JSON personas stream the whole structured payload as text deltas; only the
    leading ``response_message`` value should reach the client. A reset (tool
    iteration discarded, or a truncated attempt being retried) restarts the
    extractor alongside the client-side bubble.
    """

    def __init__(self, stream: ReplyStream) -> None:
        self._stream = stream
        self._extractor = ResponseMessageExtractor()

    async def on_delta(self, delta: str) -> None:
        text = self._extractor.feed(delta)
        if text:
            await self._stream.on_delta(text)

    async def on_reset(self) -> None:
        self._extractor = ResponseMessageExtractor()
        await self._stream.on_reset()

    async def commit_segment(self, ts: str | None = None) -> None:
        await self._stream.commit_segment(ts=ts)
        self._extractor = ResponseMessageExtractor()
