"""Register / unregister / broadcast behavior of ConnectionManager."""

from __future__ import annotations

from typing import Any

from aibil.ws.connection_manager import ConnectionManager


class FakeWS:
    def __init__(self, *, fail: bool = False) -> None:
        self.sent: list[Any] = []
        self.fail = fail

    async def send_json(self, data: Any) -> None:
        if self.fail:
            raise RuntimeError("boom")
        self.sent.append(data)


async def test_register_and_broadcast_reaches_all() -> None:
    m = ConnectionManager()
    a, b = FakeWS(), FakeWS()
    m.register("conv-1", a)
    m.register("conv-1", b)
    await m.broadcast("conv-1", {"type": "system", "content": "hi"})
    assert a.sent == [{"type": "system", "content": "hi"}]
    assert b.sent == [{"type": "system", "content": "hi"}]


async def test_broadcast_isolates_conv_ids() -> None:
    m = ConnectionManager()
    a, b = FakeWS(), FakeWS()
    m.register("conv-1", a)
    m.register("conv-2", b)
    await m.broadcast("conv-1", {"x": 1})
    assert a.sent and not b.sent


async def test_unregister_removes_connection() -> None:
    m = ConnectionManager()
    a = FakeWS()
    m.register("conv-1", a)
    m.unregister("conv-1", a)
    await m.broadcast("conv-1", {"x": 1})
    assert a.sent == []
    assert m.connections("conv-1") == set()


async def test_broadcast_drops_failed_connection() -> None:
    m = ConnectionManager()
    good = FakeWS()
    bad = FakeWS(fail=True)
    m.register("conv-1", good)
    m.register("conv-1", bad)
    await m.broadcast("conv-1", {"x": 1})
    assert good.sent == [{"x": 1}]
    assert bad not in m.connections("conv-1")
    assert good in m.connections("conv-1")


async def test_unregister_unknown_is_noop() -> None:
    m = ConnectionManager()
    m.unregister("conv-unknown", FakeWS())  # must not raise
