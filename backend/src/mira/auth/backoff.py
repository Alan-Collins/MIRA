"""Per-username exponential backoff for repeated login failures.

State is in process memory and resets on restart — acceptable for beta.
No hard lockout is used: that would let an attacker lock out known usernames.
The failure map is LRU-bounded (mirroring ws/rate_limiter.py) so scanners
probing random usernames cannot grow it without bound.
"""

from __future__ import annotations

import time
from collections import OrderedDict

# username -> (consecutive failures, monotonic time of last failure)
_failures: OrderedDict[str, tuple[int, float]] = OrderedDict()
_FAILURES_MAX = 10_000

# Delay (seconds) indexed by consecutive failure count; capped at last entry.
_BACKOFF_DELAYS = [0, 0, 0, 0, 0, 2, 4, 8, 16, 30]


def get_retry_after(username: str) -> float:
    """Seconds the caller must still wait before the next attempt (0 when allowed)."""
    entry = _failures.get(username)
    if entry is None:
        return 0.0
    count, last_failure = entry
    delay = _BACKOFF_DELAYS[min(count, len(_BACKOFF_DELAYS) - 1)]
    return max(0.0, last_failure + delay - time.monotonic())


def record_failure(username: str) -> None:
    count = _failures[username][0] + 1 if username in _failures else 1
    _failures[username] = (count, time.monotonic())
    _failures.move_to_end(username)
    while len(_failures) > _FAILURES_MAX:
        _failures.popitem(last=False)


def record_success(username: str) -> None:
    _failures.pop(username, None)


def reset_for_testing(username: str | None = None) -> None:
    """Clear backoff state. For test fixtures only."""
    if username is None:
        _failures.clear()
    else:
        _failures.pop(username, None)
