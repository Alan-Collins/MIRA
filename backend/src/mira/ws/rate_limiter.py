"""Per-user inter-event rate limiter (module-level state, process-local).

Keyed by ``(user_id, bucket)`` rather than user alone, because the two throttled
frame types cost different things: a ``chat_message`` costs an LLM turn, a
``run_code`` costs a sandbox container. One shared timer made each delay the
other — a student probing between messages was told to wait before "sending
another message", having sent nothing.
"""

from __future__ import annotations

import time
from collections import OrderedDict

CHAT = "chat"
RUN = "run"

_last_message: OrderedDict[tuple[int, str], float] = OrderedDict()
_LAST_MESSAGE_MAX = 10_000


def check_and_update(
    user_id: int, min_interval: float, bucket: str = CHAT
) -> tuple[bool, float]:
    """Check rate limit and, if allowed, record this event's timestamp.

    Returns (allowed, retry_after_seconds). retry_after_seconds is 0.0 when allowed.
    """
    key = (user_id, bucket)
    now = time.monotonic()
    last = _last_message.get(key, 0.0)
    if now - last < min_interval:
        return False, min_interval - (now - last)
    _last_message[key] = now
    _last_message.move_to_end(key)
    while len(_last_message) > _LAST_MESSAGE_MAX:
        _last_message.popitem(last=False)
    return True, 0.0


def reset_for_testing() -> None:
    _last_message.clear()
