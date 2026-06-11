"""Fire-and-forget task spawning that keeps strong references.

``asyncio.create_task`` stores only a weak reference to the task; a task whose
handle is dropped can be garbage-collected mid-flight. ``spawn`` parks every
task in a module-level set until it completes so background work (greetings,
summarisation triggers, pool replenishment) cannot vanish silently.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

logger = logging.getLogger(__name__)

_background_tasks: set[asyncio.Task] = set()


def _on_done(task: asyncio.Task) -> None:
    _background_tasks.discard(task)
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error("background task %s failed", task.get_name(), exc_info=exc)


def spawn(coro: Coroutine[Any, Any, Any], *, name: str | None = None) -> asyncio.Task:
    task = asyncio.create_task(coro, name=name)
    _background_tasks.add(task)
    task.add_done_callback(_on_done)
    return task
