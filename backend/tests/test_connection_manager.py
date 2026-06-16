"""Register / unregister / broadcast behavior of ConnectionManager."""

from __future__ import annotations

from typing import Any

from mira.ws.connection_manager import ConnectionManager


class FakeWS:
    def __init__(self, *, fail: bool = False) -> None:
        self.sent: list[Any] = []
        self.fail = fail
        self.closed_with: int | None = None

    async def send_json(self, data: Any) -> None:
        if self.fail:
            raise RuntimeError("boom")
        self.sent.append(data)

    async def close(self, code: int = 1000) -> None:
        self.closed_with = code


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


async def test_close_conv_closes_and_unregisters_all() -> None:
    m = ConnectionManager()
    a, b = FakeWS(), FakeWS()
    m.register("conv-1", a)
    m.register("conv-1", b)
    await m.close_conv("conv-1", code=4001)
    assert a.closed_with == 4001
    assert b.closed_with == 4001
    assert m.connections("conv-1") == set()


async def test_close_conv_unknown_is_noop() -> None:
    m = ConnectionManager()
    await m.close_conv("conv-unknown")  # must not raise


async def test_close_conv_unregisters_even_when_close_raises() -> None:
    m = ConnectionManager()

    class BadClose(FakeWS):
        async def close(self, code: int = 1000) -> None:
            raise RuntimeError("close boom")

    bad = BadClose()
    m.register("conv-1", bad)
    await m.close_conv("conv-1")
    assert m.connections("conv-1") == set()


# ---------------------------------------------------------------------------
# Disconnect tracking (connection-aware sweep grace)
# ---------------------------------------------------------------------------


def _clock():
    """A controllable monotonic clock for disconnect-age tests."""
    state = {"t": 0.0}

    def now() -> float:
        return state["t"]

    return state, now


async def test_is_connected_reflects_live_sockets() -> None:
    m = ConnectionManager()
    a = FakeWS()
    assert m.is_connected("conv-1") is False
    m.register("conv-1", a)
    assert m.is_connected("conv-1") is True
    m.unregister("conv-1", a)
    assert m.is_connected("conv-1") is False


async def test_disconnected_since_none_while_connected() -> None:
    m = ConnectionManager()
    m.register("conv-1", FakeWS())
    assert m.disconnected_since("conv-1") is None


async def test_disconnected_since_none_when_never_seen() -> None:
    m = ConnectionManager()
    # No record at all (e.g. a session predating a server restart).
    assert m.disconnected_since("conv-unknown") is None


async def test_disconnected_since_measures_age_after_last_socket_drops() -> None:
    state, now = _clock()
    m = ConnectionManager(now=now)
    a = FakeWS()
    m.register("conv-1", a)
    state["t"] = 100.0
    m.unregister("conv-1", a)  # stamped at t=100
    state["t"] = 142.0
    assert m.disconnected_since("conv-1") == 42.0


async def test_reconnect_clears_disconnect_record() -> None:
    state, now = _clock()
    m = ConnectionManager(now=now)
    a = FakeWS()
    m.register("conv-1", a)
    state["t"] = 10.0
    m.unregister("conv-1", a)
    assert m.disconnected_since("conv-1") == 0.0
    # A new socket joins: the disconnect record is cleared.
    m.register("conv-1", FakeWS())
    assert m.disconnected_since("conv-1") is None


async def test_disconnect_recorded_only_when_last_socket_drops() -> None:
    state, now = _clock()
    m = ConnectionManager(now=now)
    a, b = FakeWS(), FakeWS()
    m.register("conv-1", a)
    m.register("conv-1", b)
    state["t"] = 5.0
    m.unregister("conv-1", a)  # b still connected → not disconnected yet
    assert m.disconnected_since("conv-1") is None
    state["t"] = 9.0
    m.unregister("conv-1", b)  # now empty → stamped at t=9
    assert m.disconnected_since("conv-1") == 0.0


async def test_active_conv_ids_lists_only_connected() -> None:
    m = ConnectionManager()
    a, b = FakeWS(), FakeWS()
    m.register("conv-1", a)
    m.register("conv-2", b)
    m.unregister("conv-2", b)  # conv-2 now empty
    assert m.active_conv_ids() == ["conv-1"]


async def test_total_sockets_counts_every_socket() -> None:
    m = ConnectionManager()
    a, b, c = FakeWS(), FakeWS(), FakeWS()
    m.register("conv-1", a)
    m.register("conv-1", b)  # two tabs on one conversation
    m.register("conv-2", c)
    assert m.total_sockets() == 3
    assert sorted(m.active_conv_ids()) == ["conv-1", "conv-2"]


async def test_total_sockets_zero_when_empty() -> None:
    m = ConnectionManager()
    assert m.total_sockets() == 0
    assert m.active_conv_ids() == []
