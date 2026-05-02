"""Shared slowapi Limiter instance.

Defined here (not in server.py) to avoid circular imports when auth/routes.py
imports the limiter for its @limiter.limit() decorator.
"""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)


def reset_for_testing() -> None:
    """Clear all in-memory rate-limit counters. For test fixtures only."""
    limiter._storage.reset()
