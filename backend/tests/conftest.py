"""Shared pytest fixtures."""

from __future__ import annotations
from unittest.mock import AsyncMock, patch

import pytest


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
