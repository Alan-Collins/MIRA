"""Shared pytest fixtures."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient


TEST_ADMIN_PASSWORD = "StrongAdminPass1"


def _docker_available() -> bool:
    try:
        import docker
        docker.from_env().ping()
        return True
    except Exception:
        return False


_DOCKER_AVAILABLE = _docker_available()


@pytest.fixture(autouse=True)
def _stub_docker_runner_when_unavailable():
    """Patch DockerCodeRunner.start/stop to no-ops when Docker is not present.

    Tests that create the full app via TestClient call the lifespan which runs
    runner.start(). If Docker is absent the lifespan raises and the test errors
    before it can test anything. This fixture makes those tests work without
    Docker while leaving Docker-specific tests to their own skip guards.
    """
    if _DOCKER_AVAILABLE:
        yield
        return
    with patch(
        "mira.execution.docker_runner.DockerCodeRunner.start", new=AsyncMock()
    ), patch(
        "mira.execution.docker_runner.DockerCodeRunner.stop", new=AsyncMock()
    ):
        yield


@pytest.fixture(autouse=True)
def _reset_rate_limit_state():
    """Reset slowapi in-memory counters before and after every test."""
    from mira.rate_limit import reset_for_testing
    reset_for_testing()
    yield
    reset_for_testing()


@pytest.fixture(autouse=True)
def _reset_backoff_state():
    """Reset per-username backoff counters before and after every test."""
    from mira.auth.backoff import reset_for_testing
    reset_for_testing()
    yield
    reset_for_testing()


@pytest.fixture(autouse=True)
def _reset_ws_rate_limit_state():
    """Reset per-user WebSocket rate limit timestamps before and after every test."""
    from mira.ws.rate_limiter import reset_for_testing
    reset_for_testing()
    yield
    reset_for_testing()


# ---------------------------------------------------------------------------
# Module-scoped TestClient
# ---------------------------------------------------------------------------
#
# Building the FastAPI app, applying the SQLite schema, and bcrypting the admin
# password costs ~1.5 s. Sharing one app per test module and resetting DB +
# in-memory state between tests gets each test back to a clean slate at near
# zero cost. State reset:
#
# - DB: a sync sqlite3 connection truncates every user table on the same DB
#   file. The aiosqlite connection sees the empty tables on its next query.
# - admin user: re-inserted from a cached bcrypt hash (fast-mode = ~5 ms once).
# - system_config defaults: re-seeded from CONFIG_DEFAULTS.
# - ConnectionManager: in-memory websocket map cleared.
# - Rate limit / backoff / WS rate limit state: already reset by the autouse
#   fixtures above.
#
# Tests that need a truly pristine app (e.g., a different admin password or
# fresh env vars) can override the `client` fixture locally.


def _set_test_env(db_path: Path) -> None:
    os.environ["ANTHROPIC_API_KEY"] = "test-key"
    os.environ["MIRA_JWT_SECRET"] = "test-secret-for-testing-purposes-only"
    os.environ["MIRA_ADMIN_PASSWORD"] = TEST_ADMIN_PASSWORD
    os.environ["MIRA_DB_PATH"] = str(db_path)
    os.environ.setdefault("MIRA_TEST_FAST_BCRYPT", "1")


@pytest.fixture(scope="module")
def client(tmp_path_factory, request):
    """Module-scoped FastAPI TestClient with per-test DB reset."""
    tmp_path = tmp_path_factory.mktemp(f"mira_{request.module.__name__}")
    db_path = tmp_path / "test.sqlite"
    _set_test_env(db_path)

    from mira.config import get_settings
    get_settings.cache_clear()

    from mira.server import create_app
    app = create_app()
    with TestClient(app, raise_server_exceptions=True) as c:
        # Cache the seeded admin hash so per-test resets don't pay bcrypt again.
        admin_hash = _read_admin_hash(db_path)
        c._mira_admin_hash = admin_hash  # type: ignore[attr-defined]
        c._mira_db_path = str(db_path)   # type: ignore[attr-defined]
        yield c

    get_settings.cache_clear()
    os.environ.pop("MIRA_DB_PATH", None)


@pytest.fixture(autouse=True)
def _reset_app_db_state(request):
    """Reset DB + in-memory state before each test that uses the shared TestClient.

    Runs pre-test (not post-test) so we don't reach into already-torn-down
    function-scoped client fixtures defined elsewhere (e.g.,
    test_anthropic_client.py uses a same-named ``client`` fixture for a mocked
    Anthropic service — we detect by attribute and skip those).
    """
    if "client" in request.fixturenames:
        c = request.getfixturevalue("client")
        db_path = getattr(c, "_mira_db_path", None)
        admin_hash = getattr(c, "_mira_admin_hash", None)
        if db_path is not None and admin_hash is not None:
            _reset_db(db_path, admin_hash)
            c.app.state.conn_manager._conns.clear()
    yield


def _read_admin_hash(db_path: Path) -> str:
    con = sqlite3.connect(str(db_path))
    try:
        row = con.execute(
            "SELECT hashed_password FROM users WHERE username = 'admin'"
        ).fetchone()
        return row[0]
    finally:
        con.close()


def _reset_db(db_path: str, admin_hash: str) -> None:
    from mira.storage.config_repository import CONFIG_DEFAULTS

    now = datetime.now(timezone.utc).isoformat()
    con = sqlite3.connect(db_path)
    try:
        con.execute("PRAGMA foreign_keys = OFF")
        tables = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        for t in tables:
            con.execute(f"DELETE FROM {t}")
        try:
            con.execute("DELETE FROM sqlite_sequence")
        except sqlite3.OperationalError:
            pass  # sqlite_sequence only exists if an AUTOINCREMENT row exists
        con.execute(
            "INSERT INTO users"
            " (username, hashed_password, role, created_at, token_version)"
            " VALUES (?, ?, 'manager', ?, 0)",
            ("admin", admin_hash, now),
        )
        for key, value in CONFIG_DEFAULTS.items():
            con.execute(
                "INSERT OR IGNORE INTO system_config (key, value, updated_at)"
                " VALUES (?, ?, ?)",
                (key, value, now),
            )
        con.commit()
    finally:
        con.close()
