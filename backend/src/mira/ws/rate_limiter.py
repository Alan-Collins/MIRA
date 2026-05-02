"""Per-user inter-message rate limiter (module-level state, process-local)."""

from __future__ import annotations

import time
from collections import OrderedDict

_last_message: OrderedDict[int, float] = OrderedDict()
_LAST_MESSAGE_MAX = 10_000


def check_and_update(user_id: int, min_interval: float) -> tuple[bool, float]:
    """Check rate limit and, if allowed, record this message timestamp.

    Returns (allowed, retry_after_seconds). retry_after_seconds is 0.0 when allowed.
    """
    now = time.monotonic()
    last = _last_message.get(user_id, 0.0)
    if now - last < min_interval:
        return False, min_interval - (now - last)
    _last_message[user_id] = now
    _last_message.move_to_end(user_id)
    while len(_last_message) > _LAST_MESSAGE_MAX:
        _last_message.popitem(last=False)
    return True, 0.0


def reset_for_testing() -> None:
    _last_message.clear()
