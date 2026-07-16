"""LaunchStore: single-use consumption, TTL expiry, prune, and hard-cap eviction."""

from __future__ import annotations

from mira.lti.launch_store import LaunchStore


class _FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_mint_returns_distinct_state_and_nonce():
    store = LaunchStore()
    a = store.mint("iss", "cid")
    b = store.mint("iss", "cid")
    assert a.state != b.state
    assert a.nonce != b.nonce
    assert a.issuer == "iss" and a.client_id == "cid"


def test_consume_is_single_use():
    store = LaunchStore()
    minted = store.mint("iss", "cid")
    got = store.consume(minted.state)
    assert got is not None
    assert got.nonce == minted.nonce
    # Second consume of the same state fails.
    assert store.consume(minted.state) is None


def test_consume_unknown_state_returns_none():
    store = LaunchStore()
    assert store.consume("does-not-exist") is None


def test_entry_expires_after_ttl():
    clock = _FakeClock()
    store = LaunchStore(ttl_seconds=300.0, clock=clock)
    minted = store.mint("iss", "cid")
    clock.advance(301.0)
    assert store.consume(minted.state) is None


def test_prune_expired_drops_stale_entries():
    clock = _FakeClock()
    store = LaunchStore(ttl_seconds=300.0, clock=clock)
    store.mint("iss", "cid")
    store.mint("iss", "cid")
    assert len(store) == 2
    clock.advance(301.0)
    store.prune_expired()
    assert len(store) == 0


def test_hard_cap_evicts_oldest_and_never_exceeds_cap():
    store = LaunchStore(max_entries=5)
    minted = [store.mint("iss", "cid") for _ in range(20)]
    # The store must never exceed the cap regardless of flood volume.
    assert len(store) <= 5
    # The oldest entries were evicted; the newest 5 survive.
    survivors = [m for m in minted if store.consume(m.state) is not None]
    assert len(survivors) == 5
    assert survivors == minted[-5:]
