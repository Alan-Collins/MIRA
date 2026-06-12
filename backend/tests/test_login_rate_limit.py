"""Rate limiting and per-username backoff on POST /auth/login."""

from __future__ import annotations

import time
from types import SimpleNamespace

from fastapi.testclient import TestClient

TEST_ADMIN_PASSWORD = "StrongAdminPass1"


def _advance_backoff_clock(monkeypatch, seconds: float) -> None:
    """Shift the backoff module's view of time forward without sleeping."""
    import mira.auth.backoff as backoff_mod
    real_monotonic = time.monotonic
    monkeypatch.setattr(
        backoff_mod, "time",
        SimpleNamespace(monotonic=lambda: real_monotonic() + seconds),
    )


def test_login_rate_limit_429_after_10_attempts(client: TestClient):
    """11th login request from the same IP within a minute must return HTTP 429.

    Each warm-up request uses a unique username so backoff delays don't accumulate
    and consume the 1-minute rate-limit window before we reach request 11.
    """
    for i in range(10):
        client.post("/auth/login", json={"username": f"ghost{i}", "password": "wrong"})
    resp = client.post("/auth/login", json={"username": "ghost10", "password": "wrong"})
    assert resp.status_code == 429


def test_login_backoff_429_with_retry_after_after_5_failures(client: TestClient):
    """After 5 consecutive failures the 6th attempt is rejected immediately with
    429 and a Retry-After header instead of holding the connection open."""
    from mira.auth.backoff import reset_for_testing
    reset_for_testing("slowuser")

    for _ in range(5):
        resp = client.post("/auth/login", json={"username": "slowuser", "password": "wrong"})
        assert resp.status_code == 401

    start = time.monotonic()
    resp = client.post("/auth/login", json={"username": "slowuser", "password": "wrong"})
    elapsed = time.monotonic() - start

    assert resp.status_code == 429
    # _BACKOFF_DELAYS[5] == 2 s
    assert int(resp.headers["Retry-After"]) in (1, 2)
    assert elapsed < 1.0, f"429 must be immediate, took {elapsed:.2f} s"


def test_login_backoff_allows_attempt_after_window(client: TestClient, monkeypatch):
    """Once the backoff window elapses, a correct password logs in and resets
    the counter; the next failure is a plain 401 with no backoff."""
    from mira.auth.backoff import reset_for_testing
    reset_for_testing("admin")

    for _ in range(5):
        client.post("/auth/login", json={"username": "admin", "password": "wrongpass"})

    # Still inside the 2 s window: even the correct password is rejected
    resp = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    assert resp.status_code == 429

    _advance_backoff_clock(monkeypatch, 3.0)
    resp = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    assert resp.status_code == 200

    # Counter was reset: a fresh failure is a 401, not a 429
    resp = client.post("/auth/login", json={"username": "admin", "password": "wrongagain"})
    assert resp.status_code == 401


def test_backoff_state_is_lru_bounded():
    """Random-username scanners must not grow the failure map without bound."""
    import mira.auth.backoff as backoff_mod
    backoff_mod.reset_for_testing()

    limit = backoff_mod._FAILURES_MAX
    for i in range(limit + 50):
        backoff_mod.record_failure(f"scanner{i}")

    assert len(backoff_mod._failures) == limit
    # Oldest entries were evicted, newest retained
    assert "scanner0" not in backoff_mod._failures
    assert f"scanner{limit + 49}" in backoff_mod._failures


def test_login_success_still_works_under_limit(client: TestClient):
    """Valid credentials within the rate limit must return HTTP 200 with a token."""
    resp = client.post(
        "/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD}
    )
    assert resp.status_code == 200
    assert "token" in resp.json()
