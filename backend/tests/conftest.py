"""Shared pytest fixtures."""

from __future__ import annotations

import pytest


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
