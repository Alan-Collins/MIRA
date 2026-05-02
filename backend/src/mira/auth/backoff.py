"""Per-username exponential backoff for repeated login failures.

State is in process memory and resets on restart — acceptable for beta.
No hard lockout is used: that would let an attacker lock out known usernames.
"""

from __future__ import annotations

_failure_counts: dict[str, int] = {}

# Delay (seconds) indexed by consecutive failure count; capped at last entry.
_BACKOFF_DELAYS = [0, 0, 0, 0, 0, 2, 4, 8, 16, 30]


def get_backoff_delay(username: str) -> float:
    count = _failure_counts.get(username, 0)
    return float(_BACKOFF_DELAYS[min(count, len(_BACKOFF_DELAYS) - 1)])


def record_failure(username: str) -> None:
    _failure_counts[username] = _failure_counts.get(username, 0) + 1


def record_success(username: str) -> None:
    _failure_counts.pop(username, None)


def reset_for_testing(username: str | None = None) -> None:
    """Clear backoff state. For test fixtures only."""
    if username is None:
        _failure_counts.clear()
    else:
        _failure_counts.pop(username, None)
