"""Rate limiting and per-username backoff on POST /auth/login."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_ADMIN_PASSWORD = "StrongAdminPass1"


@pytest.fixture
def client(tmp_path: Path):
    os.environ["ANTHROPIC_API_KEY"] = "test-key"
    os.environ["MIRA_JWT_SECRET"] = "test-secret-for-testing-purposes-only"
    os.environ["MIRA_ADMIN_PASSWORD"] = TEST_ADMIN_PASSWORD
    os.environ["MIRA_DB_PATH"] = str(tmp_path / "test.sqlite")

    from mira.config import get_settings
    get_settings.cache_clear()

    from mira.server import create_app
    app = create_app()
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c

    get_settings.cache_clear()
    del os.environ["MIRA_DB_PATH"]


def test_login_rate_limit_429_after_10_attempts(client: TestClient):
    """11th login request from the same IP within a minute must return HTTP 429.

    Each warm-up request uses a unique username so backoff delays don't accumulate
    and consume the 1-minute rate-limit window before we reach request 11.
    """
    for i in range(10):
        client.post("/auth/login", json={"username": f"ghost{i}", "password": "wrong"})
    resp = client.post("/auth/login", json={"username": "ghost10", "password": "wrong"})
    assert resp.status_code == 429


def test_login_backoff_applies_after_5_failures(client: TestClient):
    """After 5 consecutive failures the 6th attempt incurs a server-side delay."""
    from mira.auth.backoff import reset_for_testing
    reset_for_testing("slowuser")

    for _ in range(5):
        client.post("/auth/login", json={"username": "slowuser", "password": "wrong"})

    start = time.monotonic()
    client.post("/auth/login", json={"username": "slowuser", "password": "wrong"})
    elapsed = time.monotonic() - start

    # _BACKOFF_DELAYS[5] == 2 s; allow 1.5 s floor for test timing variance
    assert elapsed >= 1.5, f"expected ≥1.5 s delay, got {elapsed:.2f} s"


def test_login_backoff_resets_on_success(client: TestClient):
    """Successful login resets the failure counter; the next failure has no delay."""
    from mira.auth.backoff import reset_for_testing
    reset_for_testing("admin")

    # 5 failures for admin (triggers backoff on next attempt)
    for _ in range(5):
        client.post("/auth/login", json={"username": "admin", "password": "wrongpass"})

    # Correct password — succeeds (after 2 s backoff delay) and resets counter
    resp = client.post("/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD})
    assert resp.status_code == 200

    # Failure after reset should complete with no meaningful delay
    start = time.monotonic()
    client.post("/auth/login", json={"username": "admin", "password": "wrongagain"})
    elapsed = time.monotonic() - start
    assert elapsed < 1.0, f"expected <1 s (no backoff), got {elapsed:.2f} s"


def test_login_success_still_works_under_limit(client: TestClient):
    """Valid credentials within the rate limit must return HTTP 200 with a token."""
    resp = client.post(
        "/auth/login", json={"username": "admin", "password": TEST_ADMIN_PASSWORD}
    )
    assert resp.status_code == 200
    assert "token" in resp.json()
